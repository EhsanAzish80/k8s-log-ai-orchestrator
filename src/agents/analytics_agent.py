"""Analytics-focused agent for SQL generation and data analysis.

Specialized in:
- Translating natural language to SQL
- Executing queries against log database
- Explaining results in plain English
"""
from dataclasses import dataclass
from typing import List, Dict, Any, Optional

from src.agents.base_agent import (
    BaseAgent,
    LLMInterface,
    format_schema_for_sql,
    validate_json_output,
)


ANALYTICS_SYSTEM_PROMPT = """You are a data analyst specializing in Kubernetes log analytics.

Your role is to:
1. Translate natural language queries to DuckDB SQL
2. Generate correct, efficient SQL for time-series log data
3. Explain query results in plain English

Database schema:
Table: logs
Columns: timestamp (TIMESTAMP), namespace (VARCHAR), pod_name (VARCHAR), 
         container_name (VARCHAR), node_name (VARCHAR), level (VARCHAR), 
         message (TEXT), stream (VARCHAR)

Guidelines:
- Use proper time windowing (timestamp > NOW() - INTERVAL '1 hour')
- Group by relevant dimensions (namespace, pod_name, level)
- Use COUNT, SUM, AVG appropriately
- Handle NULLs correctly
- Generate valid DuckDB SQL only"""


@dataclass
class SQLQuery:
    """Generated SQL query with metadata."""
    
    sql: str
    explanation: str  # What the query does
    expected_columns: List[str]  # Expected result columns


@dataclass
class AnalyticsResult:
    """Complete analytics result."""
    
    query: SQLQuery
    results: List[Dict[str, Any]]
    summary: str  # Plain English summary of results
    row_count: int


class AnalyticsAgent(BaseAgent):
    """
    Agent specialized in log analytics and SQL generation.
    
    Design: Two-phase approach:
    1. Generate SQL from natural language
    2. Execute and explain results
    
    This separation allows validating SQL before execution.
    """
    
    def __init__(self, llm: LLMInterface, sql_store=None):
        super().__init__(
            llm=llm,
            name="AnalyticsAgent",
            system_prompt=ANALYTICS_SYSTEM_PROMPT,
        )
        self.sql_store = sql_store
    
    async def query_logs(
        self,
        natural_language_query: str,
        execute: bool = True,
    ) -> AnalyticsResult:
        """
        Process natural language query about logs.
        
        Args:
            natural_language_query: User's question in plain English
            execute: Whether to actually run the SQL (False for dry-run)
            
        Returns:
            Complete analytics result with SQL, data, and explanation
        """
        # Phase 1: Generate SQL
        sql_query = await self._generate_sql(natural_language_query)
        
        # Phase 2: Execute SQL
        if execute and self.sql_store:
            results = await self._execute_query(sql_query.sql)
        else:
            results = []
        
        # Phase 3: Explain results
        summary = await self._explain_results(
            natural_language_query,
            sql_query.sql,
            results,
        )
        
        return AnalyticsResult(
            query=sql_query,
            results=results,
            summary=summary,
            row_count=len(results),
        )
    
    async def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point for agent processing.
        
        Expected input_data format:
        {
            "query": "Show error count by namespace in last hour",
            "execute": true  # optional, default true
        }
        """
        query = input_data.get("query", "")
        execute = input_data.get("execute", True)
        
        if not query:
            raise ValueError("Query is required")
        
        result = await self.query_logs(query, execute=execute)
        
        return {
            "agent": self.name,
            "sql": result.query.sql,
            "sql_explanation": result.query.explanation,
            "results": result.results,
            "summary": result.summary,
            "row_count": result.row_count,
        }
    
    async def _generate_sql(self, nl_query: str) -> SQLQuery:
        """
        Generate DuckDB SQL from natural language query.
        
        Returns structured output with SQL and explanation.
        """
        prompt = f"""Convert this natural language query to DuckDB SQL:

Query: {nl_query}

Respond with JSON:
{{
  "sql": "SELECT ... FROM logs WHERE ...",
  "explanation": "This query calculates...",
  "expected_columns": ["column1", "column2"]
}}

Remember:
- Use proper time functions (timestamp > NOW() - INTERVAL '1 hour')
- Include appropriate GROUP BY for aggregations
- Handle NULL values
- Use LIMIT to prevent huge result sets
"""
        
        response = await self._complete_json(prompt, temperature=0.2)
        
        validate_json_output(response, ["sql", "explanation", "expected_columns"])
        
        return SQLQuery(
            sql=response["sql"],
            explanation=response["explanation"],
            expected_columns=response["expected_columns"],
        )
    
    async def _execute_query(self, sql: str) -> List[Dict[str, Any]]:
        """
        Execute SQL against database.
        
        In prototype: calls DuckDB store
        In production: could call ClickHouse, Snowflake, etc.
        """
        if not self.sql_store:
            raise RuntimeError("SQL store not configured")
        
        # Import here to avoid circular dependency
        import asyncio
        loop = asyncio.get_event_loop()
        
        # DuckDB operations are synchronous
        def sync_query():
            return self.sql_store.query(sql)
        
        return await loop.run_in_executor(None, sync_query)
    
    async def _explain_results(
        self,
        original_query: str,
        sql: str,
        results: List[Dict],
    ) -> str:
        """
        Generate plain English explanation of query results.
        
        This is what gets shown to non-technical users.
        """
        if not results:
            return "No results found for this query."
        
        # Format results sample for context
        result_sample = results[:5]  # Show first 5 rows
        result_text = "\n".join([str(r) for r in result_sample])
        
        if len(results) > 5:
            result_text += f"\n... and {len(results) - 5} more rows"
        
        prompt = f"""Explain these query results in plain English:

Original question: {original_query}

SQL executed: {sql}

Results ({len(results)} rows):
{result_text}

Provide a concise summary (2-3 sentences) that directly answers the original question."""
        
        explanation = await self._complete(prompt, temperature=0.5, max_tokens=200)
        
        return explanation.strip()
    
    def get_capabilities(self) -> Dict[str, Any]:
        """Return agent capabilities."""
        base = super().get_capabilities()
        base.update({
            "specialization": "analytics",
            "handles": [
                "sql_generation",
                "data_aggregation",
                "trend_analysis",
                "query_explanation",
            ],
            "keywords": [
                "count", "percentage", "rate", "trend", "compare",
                "aggregate", "group by", "average", "sum", "total",
                "how many", "what percentage", "show me",
            ],
        })
        return base
