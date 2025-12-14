"""Test agent router functionality."""
import pytest

from src.agents.agent_router import AgentRouter, AgentType, RoutingDecision
from src.agents.base_agent import OpenAILLM


class TestRouterPatterns:
    """Test deterministic routing logic."""
    
    def test_analytics_query_routing(self):
        """Test routing of analytics-style queries."""
        # Mock LLM not needed for routing decision
        router = AgentRouter(llm=None)
        
        analytics_queries = [
            "How many errors occurred in the last hour?",
            "What percentage of pods failed yesterday?",
            "Show me error count by namespace",
            "Compare production vs staging error rates",
            "Count total warnings in the last day",
        ]
        
        for query in analytics_queries:
            decision = router.route(query)
            assert decision.agent_type == AgentType.ANALYTICS, \
                f"Expected ANALYTICS for: {query}, got {decision.agent_type}"
            assert decision.confidence > 0.5, \
                f"Low confidence ({decision.confidence}) for analytics query"
    
    def test_devops_query_routing(self):
        """Test routing of DevOps troubleshooting queries."""
        router = AgentRouter(llm=None)
        
        devops_queries = [
            "Why did pod api-server crash?",
            "What's wrong with the ingress controller?",
            "Diagnose connection timeout errors",
            "Investigate OOMKilled failures",
            "Show me all CrashLoopBackOff issues",
        ]
        
        for query in devops_queries:
            decision = router.route(query)
            assert decision.agent_type == AgentType.DEVOPS, \
                f"Expected DEVOPS for: {query}, got {decision.agent_type}"
            assert decision.confidence > 0.5
    
    def test_ambiguous_query_defaults_to_devops(self):
        """Test that unclear queries default to DevOps."""
        router = AgentRouter(llm=None)
        
        ambiguous = "Show me recent logs"
        decision = router.route(ambiguous)
        
        # Should default to DevOps but with lower confidence
        assert decision.agent_type == AgentType.DEVOPS
        assert decision.confidence <= 0.5
    
    def test_routing_metadata(self):
        """Test that routing decision includes metadata."""
        router = AgentRouter(llm=None)
        
        decision = router.route("How many crashes in production?")
        
        assert decision.confidence > 0
        assert decision.reasoning is not None
        assert isinstance(decision.matched_patterns, list)
    
    def test_pattern_scoring(self):
        """Test internal scoring mechanism."""
        router = AgentRouter(llm=None)
        
        # Query with multiple matches should score higher
        high_match = "count error rate percentage"
        low_match = "show logs"
        
        decision_high = router.route(high_match)
        decision_low = router.route(low_match)
        
        assert decision_high.confidence > decision_low.confidence


class TestAgentCapabilities:
    """Test agent capability reporting."""
    
    def test_get_capabilities(self):
        """Test getting capabilities from all agents."""
        router = AgentRouter(llm=None)
        
        capabilities = router.get_agent_capabilities()
        
        assert AgentType.DEVOPS.value in capabilities
        assert AgentType.ANALYTICS.value in capabilities
        
        # Check DevOps capabilities
        devops_caps = capabilities[AgentType.DEVOPS.value]
        assert devops_caps["name"] == "DevOpsAgent"
        assert "specialization" in devops_caps
        assert "handles" in devops_caps


@pytest.mark.asyncio
@pytest.mark.skip(reason="Requires OpenAI API key")
class TestEndToEndRouting:
    """Integration tests with real LLM (requires API key)."""
    
    async def test_analytics_agent_execution(self):
        """Test full analytics query execution."""
        from src.storage.duckdb_store import DuckDBStore
        
        llm = OpenAILLM()
        store = DuckDBStore(":memory:")
        router = AgentRouter(llm=llm, sql_store=store)
        
        result = await router.process(
            "How many logs are in the database?",
            context={"execute": True}
        )
        
        assert result["agent"] == "AnalyticsAgent"
        assert "sql" in result
        assert "summary" in result
    
    async def test_devops_agent_execution(self):
        """Test full DevOps analysis execution."""
        llm = OpenAILLM()
        router = AgentRouter(llm=llm)
        
        sample_logs = [
            {
                "timestamp": "2024-01-15T10:30:45Z",
                "level": "ERROR",
                "pod_name": "api-server-abc",
                "namespace": "production",
                "message": "OOMKilled: container exceeded memory limit",
            }
        ]
        
        result = await router.process(
            "Analyze these failures",
            context={"logs": sample_logs}
        )
        
        assert result["agent"] == "DevOpsAgent"
        assert "root_cause" in result
        assert "remediation_steps" in result
