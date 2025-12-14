"""Example demonstrating agent usage."""
import asyncio

from src.agents.agent_router import AgentRouter
from src.agents.base_agent import OpenAILLM


async def main():
    """Demonstrate agent orchestration."""
    
    # Initialize LLM (requires OPENAI_API_KEY environment variable)
    llm = OpenAILLM(model="gpt-4-turbo-preview")
    
    # Create router
    router = AgentRouter(llm=llm, sql_store=None)
    
    print("=== Agent Orchestration Demo ===\n")
    
    # Example 1: Analytics query
    print("Example 1: Analytics Query")
    print("-" * 50)
    
    analytics_query = "How many errors occurred in the last hour?"
    decision = router.route(analytics_query)
    
    print(f"Query: {analytics_query}")
    print(f"Selected agent: {decision.agent_type.value}")
    print(f"Confidence: {decision.confidence:.2f}")
    print(f"Reasoning: {decision.reasoning}")
    print(f"Matched patterns: {decision.matched_patterns}")
    print()
    
    # Example 2: DevOps query
    print("Example 2: DevOps Troubleshooting Query")
    print("-" * 50)
    
    devops_query = "Why did the api-server pod crash?"
    decision = router.route(devops_query)
    
    print(f"Query: {devops_query}")
    print(f"Selected agent: {decision.agent_type.value}")
    print(f"Confidence: {decision.confidence:.2f}")
    print(f"Reasoning: {decision.reasoning}")
    print(f"Matched patterns: {decision.matched_patterns}")
    print()
    
    # Example 3: Ambiguous query
    print("Example 3: Ambiguous Query")
    print("-" * 50)
    
    ambiguous_query = "Show me recent logs"
    decision = router.route(ambiguous_query)
    
    print(f"Query: {ambiguous_query}")
    print(f"Selected agent: {decision.agent_type.value}")
    print(f"Confidence: {decision.confidence:.2f}")
    print(f"Reasoning: {decision.reasoning}")
    print()
    
    # Example 4: Full processing (requires API key)
    print("Example 4: Full DevOps Analysis")
    print("-" * 50)
    
    sample_logs = [
        {
            "timestamp": "2024-01-15T10:30:45Z",
            "level": "ERROR",
            "pod_name": "api-server-abc",
            "namespace": "production",
            "message": "OOMKilled: container exceeded memory limit",
        },
        {
            "timestamp": "2024-01-15T10:31:12Z",
            "level": "ERROR",
            "pod_name": "api-server-abc",
            "namespace": "production",
            "message": "Container restarted due to exit code 137",
        },
        {
            "timestamp": "2024-01-15T10:32:05Z",
            "level": "ERROR",
            "pod_name": "api-server-xyz",
            "namespace": "production",
            "message": "Fatal: out of memory",
        },
    ]
    
    try:
        result = await router.process(
            query="Analyze these pod failures and suggest remediation",
            context={"logs": sample_logs}
        )
        
        print(f"Agent used: {result['agent']}")
        print(f"\nRoot cause: {result['root_cause']}")
        print(f"\nRemediation steps:")
        for i, step in enumerate(result['remediation_steps'], 1):
            print(f"  {i}. {step}")
        print(f"\nUrgency: {result['urgency']}")
        
    except Exception as e:
        print(f"Error (likely missing API key): {e}")
        print("Set OPENAI_API_KEY environment variable to run full analysis")
    
    print("\n" + "=" * 50)
    
    # Show agent capabilities
    print("\nAgent Capabilities:")
    capabilities = router.get_agent_capabilities()
    for agent_type, caps in capabilities.items():
        print(f"\n{agent_type}:")
        print(f"  Specialization: {caps.get('specialization', 'N/A')}")
        print(f"  Handles: {', '.join(caps.get('handles', []))}")


if __name__ == "__main__":
    asyncio.run(main())
