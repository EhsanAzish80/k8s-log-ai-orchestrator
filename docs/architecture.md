# Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                         S3-Compatible Storage                    │
│                    (MinIO, AWS S3, LocalStack)                   │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         │ New object events
                         │
                    ┌────▼─────┐
                    │ S3       │
                    │ Watcher  │
                    └────┬─────┘
                         │
                         │ Raw logs
                         │
                    ┌────▼─────┐
                    │ Log      │
                    │ Parser   │
                    └────┬─────┘
                         │
                ┌────────┴────────┐
                │                 │
           ┌────▼─────┐     ┌────▼─────┐
           │ DuckDB   │     │ FAISS    │
           │ (SQL)    │     │ (Vector) │
           └────┬─────┘     └────┬─────┘
                │                 │
                └────────┬────────┘
                         │
                    ┌────▼─────┐
                    │ Agents   │
                    │ Layer    │
                    └────┬─────┘
                         │
                    ┌────▼─────┐
                    │ FastAPI  │
                    │ REST API │
                    └──────────┘
```

## Data Flow

1. **Ingestion**: S3 watcher polls for new log files (or receives event notifications)
2. **Parsing**: K8s JSON logs are parsed and normalized
3. **Storage**:
   - Structured fields (timestamp, namespace, pod, level) → DuckDB
   - Log messages → Embedding model → FAISS index
4. **Query Processing**:
   - Natural language query → Agent (DevOps or Analytics)
   - Agent decides: SQL query, vector search, or hybrid
   - Results formatted and returned via API

## Agent Decision Logic

**DevOps Agent** (troubleshooting):
- Queries about specific errors, crashes, restarts → Semantic search (FAISS)
- Time-filtered searches → SQL with vector search results
- Examples: "Show OOMKilled errors", "Find connection timeouts"

**Analytics Agent** (aggregations):
- Queries about trends, percentages, comparisons → Pure SQL (DuckDB)
- Time-series aggregations (GROUP BY hour/day)
- Examples: "Error rate by namespace", "Pod restart counts"

## Technology Choices

- **DuckDB**: Embedded OLAP database, excellent for time-series analytics, no server required
- **FAISS**: Fast approximate nearest neighbors, GPU-optional, good for prototypes
- **FastAPI**: Modern async Python framework, auto-generated OpenAPI docs
- **LangChain**: Agent orchestration, SQL generation from natural language
- **Sentence-Transformers**: Local embedding model, no API calls for vectors

## Scaling Considerations (Future)

This prototype uses local storage. For production:
- Replace DuckDB with ClickHouse or Snowflake
- Replace FAISS with Pinecone, Weaviate, or pgvector
- Add message queue (Kafka, SQS) for ingestion pipeline
- Implement horizontal scaling for API layer
- Add authentication, rate limiting, multi-tenancy
