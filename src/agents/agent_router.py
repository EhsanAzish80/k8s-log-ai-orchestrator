"""Agent router with deterministic routing logic.

Routes user queries to appropriate specialized agent based on:
- Keyword matching
- Query structure analysis
- Explicit routing rules

Design: No black-box chains. Every routing decision is explicit and debuggable.
"""
from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict, Any, List
import re

from src.agents.base_agent import LLMInterface
from src.agents.devops_agent import DevOpsAgent
from src.agents.analytics_agent import AnalyticsAgent
from src.logging_config import get_logger


class AgentType(str, Enum):
    """Available agent types."""
    DEVOPS = "devops"
    ANALYTICS = "analytics"
    UNKNOWN = "unknown"


@dataclass
class RoutingDecision:
    """Routing decision with explanation."""
    
    agent_type: AgentType
    confidence: float  # 0.0 to 1.0
    reasoning: str
    matched_patterns: List[str]


class AgentRouter:
    """
    Deterministic router that selects appropriate agent for user query.
    
    Design principles:
    1. Rule-based routing (no LLM for routing itself)
    2. Explicit pattern matching (debuggable)
    3. Confidence scores for ambiguous cases
    4. Fallback to DevOps agent for unclear queries
    
    Extension: Add new agents by adding to AGENT_PATTERNS and instantiating in __init__
    """
    
    # Routing patterns (order matters - first match wins)
    AGENT_PATTERNS = {
        AgentType.ANALYTICS: {
            # SQL/aggregation keywords
            "keywords": [
                "count", "percentage", "rate", "average", "sum", "total",
                "how many", "what percentage", "group by", "aggregate",
                "trend", "over time", "compare", "statistics", "metrics",
                "show me all", "list all",
            ],
            # Question patterns
            "patterns": [
                r"how many.*\?",
                r"what (percentage|percent).*\?",
                r"compare .* (and|vs|versus) .*",
                r"show .* (by|per) .*",
                r"(count|total|sum) .* (by|per|in) .*",
            ],
        },
        AgentType.DEVOPS: {
            # Troubleshooting keywords
            "keywords": [
                "crash", "error", "fail", "failure", "problem", "issue",
                "down", "timeout", "killed", "oom", "restart", "backoff",
                "unavailable", "unreachable", "unhealthy", "degraded",
                "why", "diagnose", "troubleshoot", "investigate",
                "root cause", "what happened", "what's wrong",
            ],
            # Troubleshooting patterns
            "patterns": [
                r"why (is|are|did).*\?",
                r"what('s| is) (wrong|happening|causing).*\?",
                r"(diagnose|analyze|investigate|troubleshoot).*",
                r".*(crash|fail|error|problem|issue).*",
            ],
        },
    }
    
    def __init__(self, llm: LLMInterface, sql_store=None):
        """
        Initialize router with agent instances.
        
        Args:
            llm: LLM interface to pass to agents
            sql_store: SQL database store for analytics queries
        """
        # Instantiate specialized agents
        self.agents = {
            AgentType.DEVOPS: DevOpsAgent(llm),
            AgentType.ANALYTICS: AnalyticsAgent(llm, sql_store),
        }
        self.logger = get_logger("AGENT.ROUTER")
    
    def route(self, query: str) -> RoutingDecision:
        """
        Determine which agent should handle the query.
        
        Algorithm:
        1. Normalize query (lowercase, strip)
        2. Check each agent's patterns in priority order
        3. Calculate confidence based on number of matches
        4. Return highest confidence decision
        
        Args:
            query: User's natural language query
            
        Returns:
            RoutingDecision with selected agent and reasoning
        """
        query_lower = query.lower().strip()
        
        # Score each agent type
        scores = {}
        matched_patterns = {}
        
        for agent_type, patterns in self.AGENT_PATTERNS.items():
            score, matches = self._score_query(query_lower, patterns)
            scores[agent_type] = score
            matched_patterns[agent_type] = matches
        
        # Select highest scoring agent
        best_agent = max(scores, key=scores.get)
        best_score = scores[best_agent]
        best_matches = matched_patterns[best_agent]
        
        # If no strong match, default to DevOps (more general)
        if best_score == 0:
            return RoutingDecision(
                agent_type=AgentType.DEVOPS,
                confidence=0.5,
                reasoning="No specific patterns matched - defaulting to DevOps agent",
                matched_patterns=[],
            )
        
        # Normalize confidence (score to 0-1 range)
        # Max score is ~5 (multiple keyword + pattern matches)
        confidence = min(best_score / 5.0, 1.0)
        
        return RoutingDecision(
            agent_type=best_agent,
            confidence=confidence,
            reasoning=f"Matched {len(best_matches)} patterns for {best_agent.value}",
            matched_patterns=best_matches,
        )
    
    async def process(
        self,
        query: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Route query to appropriate agent and return result.
        
        This is the main entry point for query processing.
        
        Args:
            query: User's natural language query
            context: Optional context (logs, time_window, namespace, etc.)
            
        Returns:
            Agent processing result with routing metadata
        """
        # Route to agent
        decision = self.route(query)
        
        self.logger.info(
            "Routing decision",
            agent=decision.agent_type.value,
            confidence=f"{decision.confidence:.2f}",
            reasoning=decision.reasoning,
            matched_count=len(decision.matched_patterns)
        )
        
        # Get selected agent
        agent = self.agents[decision.agent_type]
        
        # Prepare input based on agent type
        if decision.agent_type == AgentType.ANALYTICS:
            input_data = {
                "query": query,
                "execute": context.get("execute", True) if context else True,
            }
        elif decision.agent_type == AgentType.DEVOPS:
            input_data = {
                "logs": context.get("logs", []) if context else [],
                "time_window": context.get("time_window") if context else None,
                "namespace": context.get("namespace") if context else None,
            }
        else:
            input_data = {"query": query}
        
        # Process with selected agent
        result = await agent.process(input_data)
        
        # Add routing metadata
        result["routing"] = {
            "selected_agent": decision.agent_type.value,
            "confidence": decision.confidence,
            "reasoning": decision.reasoning,
            "matched_patterns": decision.matched_patterns,
        }
        
        return result
    
    def _score_query(
        self,
        query: str,
        patterns: Dict[str, List[str]],
    ) -> tuple[float, List[str]]:
        """
        Score how well query matches agent patterns.
        
        Returns:
            (score, list of matched patterns)
        """
        score = 0.0
        matched = []
        
        # Check keyword matches
        for keyword in patterns.get("keywords", []):
            if keyword in query:
                score += 1.0
                matched.append(f"keyword: {keyword}")
        
        # Check regex patterns
        for pattern in patterns.get("patterns", []):
            if re.search(pattern, query, re.IGNORECASE):
                score += 2.0  # Patterns weighted higher than simple keywords
                matched.append(f"pattern: {pattern}")
        
        return score, matched
    
    def get_agent_capabilities(self) -> Dict[str, Any]:
        """
        Return capabilities of all registered agents.
        
        Useful for debugging and introspection.
        """
        return {
            agent_type.value: agent.get_capabilities()
            for agent_type, agent in self.agents.items()
        }
    
    def add_agent(self, agent_type: AgentType, agent_instance, patterns: Dict):
        """
        Add new agent to router dynamically.
        
        Extension point for adding custom agents without modifying router code.
        
        Args:
            agent_type: Unique identifier for agent
            agent_instance: Instance of agent (must implement process() method)
            patterns: Routing patterns (keywords and regex patterns)
        """
        self.agents[agent_type] = agent_instance
        self.AGENT_PATTERNS[agent_type] = patterns
        
        print(f"Added agent: {agent_type.value}")


# Convenience function for simple routing
async def route_and_process(
    query: str,
    llm: LLMInterface,
    context: Optional[Dict[str, Any]] = None,
    sql_store=None,
) -> Dict[str, Any]:
    """
    One-shot routing and processing.
    
    Useful for simple use cases where you don't need to reuse router instance.
    
    Example:
        result = await route_and_process(
            "How many errors in the last hour?",
            llm=OpenAILLM(),
            sql_store=my_duckdb_store,
        )
    """
    router = AgentRouter(llm=llm, sql_store=sql_store)
    return await router.process(query, context)
