"""Query endpoints for natural language log analysis."""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()


class QueryRequest(BaseModel):
    """Natural language query request."""

    query: str = Field(..., description="Natural language query about K8s logs")
    namespace: Optional[str] = Field(None, description="Filter by namespace")
    time_range: Optional[str] = Field(None, description="Time range (e.g., '1h', '24h')")
    max_results: int = Field(100, ge=1, le=1000, description="Maximum results to return")


class QueryResponse(BaseModel):
    """Query response with results and metadata."""

    query: str
    results: list
    sql_executed: Optional[str] = None
    execution_time_ms: float
    result_count: int


@router.post("/", response_model=QueryResponse)
async def query_logs(request: QueryRequest):
    """
    Execute natural language query against indexed K8s logs.

    Combines semantic search (FAISS) with structured queries (DuckDB)
    to answer questions about pod failures, errors, warnings, etc.
    """
    # TODO: Implement agent orchestration
    # 1. Parse query intent (DevOps vs Analytics)
    # 2. Route to appropriate agent
    # 3. Execute search/SQL
    # 4. Format and return results

    raise HTTPException(
        status_code=501,
        detail="Query endpoint not yet implemented - see src/agents/",
    )


@router.get("/examples")
async def get_example_queries():
    """Return example queries users can try."""
    return {
        "examples": [
            {
                "query": "Show me all pod crashes in the last hour",
                "description": "Time-filtered semantic search",
            },
            {
                "query": "Which pods restarted in namespace production?",
                "description": "Namespace-filtered structured query",
            },
            {
                "query": "Summarize errors from nginx pods",
                "description": "LLM-powered summarization",
            },
            {
                "query": "What percentage of pods had OOMKilled errors yesterday?",
                "description": "Aggregation query",
            },
        ]
    }
