# k8s-log-ai-orchestrator

Ingests Kubernetes logs from S3-compatible storage, indexes them for semantic search, and exposes natural-language query interfaces for DevOps troubleshooting and log analytics.

## What This Demonstrates

- **Event-driven log ingestion** from S3-compatible object storage (MinIO, AWS S3)
- **Structured storage** of unstructured logs using DuckDB for SQL analytics
- **Semantic search** via FAISS vector index with sentence embeddings
- **AI agent interface** using LangChain + OpenAI (or compatible) for natural-language queries
- **REST API** built with FastAPI for programmatic access
- **Minimal dependencies** – runs locally without Kubernetes cluster required

## Quick Start

```bash
# 1. Clone and setup environment
cp .env.example .env  # Edit with your OpenAI key

# 2. Install dependencies
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 3. Start local S3 (MinIO) - optional for testing
docker run -p 9000:9000 -p 9001:9001 minio/minio server /data --console-address ":9001"

# 4. Run the API server
uvicorn src.api.main:app --reload

# 5. Query logs
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Show me all pod crashes in the last hour"}'
```

## Example Queries

Once logs are indexed, the system can answer:

- "Which pods restarted in namespace production between 2pm and 3pm?"
- "Show error logs containing 'connection timeout' from nginx pods"
- "Summarize failures in the ingress controller from the last 24 hours"
- "What percentage of pods had OOMKilled errors yesterday?"
- "List all warnings from etcd nodes"

Queries combine semantic understanding (via embeddings) with structured SQL (via DuckDB) for precise results.

## Project Structure

```
src/
├── api/              # FastAPI endpoints
├── agents/           # LangChain-based query agents (DevOps, Analytics)
├── ingestion/        # S3 event watchers and log parsers
└── storage/          # DuckDB + FAISS storage layers

data/                 # Local databases and indexes (gitignored)
tests/                # Unit and integration tests
docs/                 # Architecture diagrams and examples
```

## What This Is

A **working prototype** that demonstrates:
- Real-time log ingestion from object storage
- Hybrid search (semantic + SQL) on log data
- LLM-powered query interface that translates natural language to database operations

## What This Is Not

- **Not production-ready** – lacks authentication, rate limiting, monitoring, multi-tenancy
- **Not a log shipper** – assumes logs are already in S3 (use Fluentd/Fluent Bit for that)
- **Not a replacement for observability platforms** – this is a proof-of-concept for AI-driven log analysis
- **Not horizontally scalable** – uses local DuckDB/FAISS (would need distributed storage for scale)

## Architecture

1. **Ingestion Layer**: Polls S3 for new log files, parses K8s JSON logs
2. **Storage Layer**: Writes to DuckDB (structured queries) + FAISS (semantic search)
3. **Agent Layer**: LangChain agents decide whether to use SQL, vector search, or both
4. **API Layer**: FastAPI exposes `/query`, `/health`, and `/metrics` endpoints

## Requirements

- Python 3.10+
- OpenAI API key (or compatible endpoint like OpenRouter, LocalAI)
- 2GB RAM minimum for local FAISS index
- S3-compatible storage (AWS S3, MinIO, LocalStack)

## Development

```bash
# Run tests
pytest

# Format code
black src/ tests/

# Lint
ruff check src/ tests/

# Type check
mypy src/
```

## License

MIT
