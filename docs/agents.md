# Agent Orchestration Layer

## Overview

The agent layer provides AI-powered analysis of Kubernetes logs through specialized agents coordinated by a deterministic router.

## Architecture

```
User Query
    ↓
Agent Router (deterministic, rule-based)
    ↓
    ├── DevOps Agent → Failure analysis + remediation
    ├── Analytics Agent → SQL generation + execution
    └── [Future agents...]
```

## Agents

### DevOps Agent

**Specialization**: Troubleshooting and failure analysis

**Input**:
- Logs (list of normalized log entries)
- Optional time window
- Optional namespace filter

**Output**:
```json
{
  "failure_patterns": [
    {
      "type": "OOMKilled",
      "affected_pods": ["api-server-abc"],
      "frequency": 3,
      "severity": "high",
      "evidence": ["log line 1", "log line 2"]
    }
  ],
  "root_cause": "Container memory limits set too low for actual workload",
  "remediation_steps": [
    "Increase memory limit in deployment spec to 2Gi",
    "Add memory monitoring alerts",
    "Review application memory leaks"
  ],
  "urgency": "high"
}
```

**Example queries**:
- "Why did these pods crash?"
- "What's causing the connection timeouts?"
- "Diagnose the OOMKilled errors"

### Analytics Agent

**Specialization**: Data analysis and SQL generation

**Input**:
- Natural language query
- Execute flag (optional, for dry-run)

**Output**:
```json
{
  "sql": "SELECT namespace, COUNT(*) as error_count FROM logs WHERE level = 'ERROR' AND timestamp > NOW() - INTERVAL '1 hour' GROUP BY namespace",
  "sql_explanation": "This query counts errors by namespace in the last hour",
  "results": [
    {"namespace": "production", "error_count": 23},
    {"namespace": "staging", "error_count": 5}
  ],
  "summary": "In the last hour, production had 23 errors while staging had 5 errors.",
  "row_count": 2
}
```

**Example queries**:
- "How many errors in the last hour?"
- "What percentage of pods failed yesterday?"
- "Compare error rates between namespaces"

## Router

The router uses **deterministic, rule-based routing** (not LLM-based) for:
- **Debuggability**: Every routing decision is explicit
- **Reliability**: No hallucination or prompt injection risks
- **Performance**: Sub-millisecond routing decisions
- **Cost**: No LLM API calls for routing

### Routing Logic

**Analytics Agent** selected when query contains:
- Keywords: `count`, `percentage`, `rate`, `average`, `total`, `compare`
- Patterns: "how many...", "what percentage...", "show ... by ..."

**DevOps Agent** selected when query contains:
- Keywords: `crash`, `error`, `fail`, `timeout`, `killed`, `why`, `diagnose`
- Patterns: "why did...", "what's wrong...", "investigate..."

**Default**: DevOps agent (more general troubleshooting)

### Routing Confidence

Each decision includes confidence score (0-1):
- **>0.8**: Strong match (multiple patterns)
- **0.5-0.8**: Moderate match (some patterns)
- **<0.5**: Weak match (defaults)

## Usage

### Basic Usage

```python
from src.agents.agent_router import AgentRouter
from src.agents.base_agent import OpenAILLM
from src.storage.duckdb_store import DuckDBStore

# Setup
llm = OpenAILLM(api_key="your-key")
sql_store = DuckDBStore("./data/logs.duckdb")
router = AgentRouter(llm=llm, sql_store=sql_store)

# Process query (router selects appropriate agent)
result = await router.process(
    query="How many errors in the last hour?",
    context={"execute": True}
)

print(f"Agent used: {result['routing']['selected_agent']}")
print(f"Confidence: {result['routing']['confidence']}")
print(f"Result: {result['summary']}")
```

### DevOps Analysis

```python
# Analyze logs for failures
sample_logs = [
    {
        "timestamp": "2024-01-15T10:30:45Z",
        "level": "ERROR",
        "pod_name": "api-server-abc",
        "namespace": "production",
        "message": "OOMKilled: container exceeded memory limit",
    },
    # ... more logs
]

result = await router.process(
    query="Diagnose these failures",
    context={
        "logs": sample_logs,
        "namespace": "production",
        "time_window": "1h"
    }
)

print(f"Root cause: {result['root_cause']}")
for step in result['remediation_steps']:
    print(f"- {step}")
```

### Analytics Queries

```python
# Generate and execute SQL
result = await router.process(
    query="Show error count by namespace in last 24 hours",
    context={"execute": True}
)

print(f"SQL: {result['sql']}")
print(f"Results: {result['results']}")
print(f"Summary: {result['summary']}")
```

### Manual Agent Selection

```python
from src.agents.devops_agent import DevOpsAgent
from src.agents.analytics_agent import AnalyticsAgent

# Use specific agent directly
devops = DevOpsAgent(llm)
analysis = await devops.analyze_logs(logs, time_window="1h")

analytics = AnalyticsAgent(llm, sql_store)
result = await analytics.query_logs("Count errors")
```

## LLM Provider Abstraction

The system supports multiple LLM providers through a common interface:

```python
from src.agents.base_agent import OpenAILLM, LLMInterface

# OpenAI (default)
llm = OpenAILLM(api_key="sk-...", model="gpt-4-turbo-preview")

# OpenAI-compatible endpoint (e.g., LocalAI)
llm = OpenAILLM(
    api_key="not-needed",
    base_url="http://localhost:8080/v1"
)

# Custom provider (implement LLMInterface)
class CustomLLM(LLMInterface):
    async def complete(self, messages, temperature, max_tokens):
        # Your implementation
        pass
```

## Adding New Agents

Extend the system by implementing `BaseAgent`:

```python
from src.agents.base_agent import BaseAgent

class SecurityAgent(BaseAgent):
    def __init__(self, llm):
        super().__init__(
            llm=llm,
            name="SecurityAgent",
            system_prompt="You are a security analyst..."
        )
    
    async def process(self, input_data):
        # Your agent logic
        return {"findings": [...]}

# Register with router
from src.agents.agent_router import AgentType

router.add_agent(
    agent_type=AgentType.SECURITY,
    agent_instance=SecurityAgent(llm),
    patterns={
        "keywords": ["vulnerability", "exploit", "breach"],
        "patterns": [r"security.*", r"unauthorized.*"]
    }
)
```

## Design Decisions

### Why Not LangChain?

LangChain adds complexity and obscures control flow. This implementation:
- **Explicit prompts**: Every prompt is visible in code
- **No hidden chains**: All LLM calls are logged
- **Easy debugging**: Stack traces point to actual code, not framework internals
- **Smaller footprint**: 4 files vs dozens of dependencies

### Why Deterministic Routing?

Using an LLM for routing adds:
- **Latency**: Extra 200-500ms per query
- **Cost**: $0.001-0.01 per routing decision
- **Unpredictability**: Same query might route differently
- **Risk**: Prompt injection could manipulate routing

Rule-based routing is:
- **Fast**: <1ms routing decisions
- **Free**: No API calls
- **Deterministic**: Same query always routes to same agent
- **Debuggable**: Print routing decision with full reasoning

### Why Structured Outputs?

All agents return validated JSON because:
- **Type safety**: Results are predictable
- **Testing**: Easy to assert on structure
- **UI integration**: Frontend knows what to expect
- **Debugging**: Invalid outputs fail early with clear errors

## Testing

```bash
# Run router tests
pytest tests/test_router.py -v

# Test with real LLM (requires API key)
export OPENAI_API_KEY=sk-...
pytest tests/test_router.py -v --run-integration
```

## Monitoring

All LLM calls are logged with:
- Agent name
- Call count
- User message (truncated)
- Token usage
- Response preview

Example output:
```
[DevOpsAgent] LLM call #1
  User: Analyze the following Kubernetes logs...
  Tokens: 1523
  Response: {"failure_patterns": [{"type": "OOMKilled"...

[AnalyticsAgent] LLM call #1 (JSON mode)
  User: Convert this natural language query to SQL...
  JSON keys: ['sql', 'explanation', 'expected_columns']
```

## Configuration

Set LLM parameters in `.env`:

```bash
OPENAI_API_KEY=sk-your-key
OPENAI_MODEL=gpt-4-turbo-preview

# Or use compatible endpoint
OPENAI_BASE_URL=http://localhost:8080/v1
```
