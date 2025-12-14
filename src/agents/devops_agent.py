"""DevOps-focused agent for troubleshooting and failure analysis.

Specialized in:
- Failure pattern detection in logs
- Root cause analysis
- Remediation suggestions
"""
from dataclasses import dataclass
from typing import List, Dict, Any, Optional

from src.agents.base_agent import (
    BaseAgent,
    LLMInterface,
    format_log_context,
    validate_json_output,
)


DEVOPS_SYSTEM_PROMPT = """You are a Kubernetes DevOps expert specializing in log analysis and incident response.

Your role is to:
1. Identify failure patterns in Kubernetes logs
2. Determine probable root causes
3. Suggest concrete remediation steps

Be direct and technical. Cite specific log entries. Avoid speculation without evidence.
Focus on actionable insights that reduce mean time to recovery (MTTR)."""


@dataclass
class FailurePattern:
    """Detected failure pattern from logs."""
    
    pattern_type: str  # "OOMKilled", "CrashLoopBackOff", "NetworkTimeout", etc.
    affected_pods: List[str]
    frequency: int
    severity: str  # "critical", "high", "medium", "low"
    evidence: List[str]  # Specific log lines supporting this pattern


@dataclass
class DevOpsAnalysis:
    """Complete analysis result from DevOps agent."""
    
    failure_patterns: List[FailurePattern]
    root_cause: str
    remediation_steps: List[str]
    urgency: str  # "immediate", "high", "normal", "low"
    affected_resources: Dict[str, List[str]]  # namespace -> [pods]


class DevOpsAgent(BaseAgent):
    """
    Agent specialized in DevOps troubleshooting workflows.
    
    Design: Uses structured prompts to extract specific information.
    Output is always validated against expected schema.
    """
    
    def __init__(self, llm: LLMInterface):
        super().__init__(
            llm=llm,
            name="DevOpsAgent",
            system_prompt=DEVOPS_SYSTEM_PROMPT,
        )
    
    async def analyze_logs(
        self,
        logs: List[Dict[str, Any]],
        time_window: Optional[str] = None,
        namespace_filter: Optional[str] = None,
    ) -> DevOpsAnalysis:
        """
        Analyze logs for failures and generate remediation advice.
        
        Args:
            logs: List of normalized log entries
            time_window: Optional time range (e.g., "last 1 hour")
            namespace_filter: Optional namespace to focus on
            
        Returns:
            Structured analysis with patterns, root cause, and remediation
        """
        # Filter logs if needed
        filtered_logs = self._filter_logs(logs, namespace_filter)
        
        if not filtered_logs:
            return DevOpsAnalysis(
                failure_patterns=[],
                root_cause="No logs available for analysis",
                remediation_steps=["Verify log ingestion is working"],
                urgency="normal",
                affected_resources={},
            )
        
        # Format logs for LLM
        log_context = format_log_context(filtered_logs, max_logs=100)
        
        # Build analysis prompt
        prompt = self._build_analysis_prompt(log_context, time_window, namespace_filter)
        
        # Get structured analysis from LLM
        analysis_json = await self._complete_json(prompt, temperature=0.3)
        
        # Validate and parse response
        validate_json_output(analysis_json, [
            "failure_patterns",
            "root_cause",
            "remediation_steps",
            "urgency",
        ])
        
        return self._parse_analysis(analysis_json)
    
    async def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point for agent processing.
        
        Expected input_data format:
        {
            "logs": [...],
            "time_window": "1h",  # optional
            "namespace": "production",  # optional
        }
        """
        logs = input_data.get("logs", [])
        time_window = input_data.get("time_window")
        namespace = input_data.get("namespace")
        
        analysis = await self.analyze_logs(logs, time_window, namespace)
        
        return {
            "agent": self.name,
            "failure_patterns": [
                {
                    "type": p.pattern_type,
                    "affected_pods": p.affected_pods,
                    "frequency": p.frequency,
                    "severity": p.severity,
                    "evidence": p.evidence,
                }
                for p in analysis.failure_patterns
            ],
            "root_cause": analysis.root_cause,
            "remediation_steps": analysis.remediation_steps,
            "urgency": analysis.urgency,
            "affected_resources": analysis.affected_resources,
        }
    
    def _filter_logs(
        self,
        logs: List[Dict],
        namespace_filter: Optional[str] = None,
    ) -> List[Dict]:
        """Filter logs by namespace if specified."""
        if not namespace_filter:
            return logs
        
        return [
            log for log in logs
            if log.get("namespace") == namespace_filter
        ]
    
    def _build_analysis_prompt(
        self,
        log_context: str,
        time_window: Optional[str],
        namespace: Optional[str],
    ) -> str:
        """Construct prompt for failure analysis."""
        prompt_parts = ["Analyze the following Kubernetes logs and identify failure patterns:\n"]
        
        if time_window:
            prompt_parts.append(f"Time window: {time_window}\n")
        
        if namespace:
            prompt_parts.append(f"Namespace: {namespace}\n")
        
        prompt_parts.append(f"\nLogs:\n{log_context}\n")
        
        prompt_parts.append("""
Provide analysis in the following JSON format:
{
  "failure_patterns": [
    {
      "pattern_type": "OOMKilled | CrashLoopBackOff | NetworkTimeout | ImagePullError | etc",
      "affected_pods": ["pod-1", "pod-2"],
      "frequency": 5,
      "severity": "critical | high | medium | low",
      "evidence": ["log line 1", "log line 2"]
    }
  ],
  "root_cause": "Detailed explanation of the underlying problem",
  "remediation_steps": [
    "Step 1: Specific action to take",
    "Step 2: Another action"
  ],
  "urgency": "immediate | high | normal | low",
  "affected_resources": {
    "production": ["pod-1", "pod-2"],
    "staging": ["pod-3"]
  }
}

Focus on:
- Concrete evidence from logs
- Actionable remediation steps
- Realistic urgency assessment
""")
        
        return "".join(prompt_parts)
    
    def _parse_analysis(self, json_data: Dict) -> DevOpsAnalysis:
        """Parse LLM JSON output into typed dataclass."""
        patterns = [
            FailurePattern(
                pattern_type=p.get("pattern_type", "unknown"),
                affected_pods=p.get("affected_pods", []),
                frequency=p.get("frequency", 0),
                severity=p.get("severity", "unknown"),
                evidence=p.get("evidence", []),
            )
            for p in json_data.get("failure_patterns", [])
        ]
        
        return DevOpsAnalysis(
            failure_patterns=patterns,
            root_cause=json_data.get("root_cause", "Unknown"),
            remediation_steps=json_data.get("remediation_steps", []),
            urgency=json_data.get("urgency", "normal"),
            affected_resources=json_data.get("affected_resources", {}),
        )
    
    def get_capabilities(self) -> Dict[str, Any]:
        """Return agent capabilities."""
        base = super().get_capabilities()
        base.update({
            "specialization": "devops_troubleshooting",
            "handles": [
                "failure_pattern_detection",
                "root_cause_analysis",
                "remediation_suggestions",
            ],
            "keywords": [
                "crash", "error", "fail", "down", "timeout",
                "oom", "killed", "restart", "backoff",
            ],
        })
        return base
