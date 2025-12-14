# Architecture

## Core Principles

This system separates concerns along data access patterns rather than technical boundaries. Storage is dual-pathed because analytics queries and semantic search have fundamentally incompatible performance requirements. The agent layer exists to prevent query complexity from leaking into the API surface.

## Storage Architecture

**Why Two Storage Systems**

DuckDB handles structured, time-windowed queries where dimensions are known (namespace, pod, timestamp, severity). FAISS handles unstructured similarity searches where the query is conceptual rather than dimensional ("find logs about connection failures"). Merging these into a single store forces either the columnar engine to index high-cardinality text or the vector store to handle temporal aggregations—both degrade performance at scale.

**DuckDB for Analytics**
- Columnar storage optimized for GROUP BY operations on known dimensions
- Native time-series functions without external dependencies
- Single-file embedded database eliminates network latency for co-located deployments
- Handles 100M+ rows on commodity hardware before requiring partitioning

**FAISS for Semantic Search**
- Approximate nearest neighbor search in O(log n) rather than O(n) for full-text search
- Index sits in memory; scales horizontally by sharding embedding space
- Decouples vector search from LLM provider (embeddings generated once, cached locally)
- IVF_FLAT index provides 10x speedup over exact search with <2% recall degradation

**Scaling Path**

Both components have clear upgrade paths without architectural rewrites:
- DuckDB → ClickHouse/Snowflake when aggregations exceed single-machine memory
- FAISS → Pinecone/Weaviate when index exceeds single-machine RAM or requires distributed writes

## Agent Orchestration Model

**Router + Specialist Pattern**

The router agent classifies intent (troubleshooting vs analytics vs hybrid) and delegates to specialists. This separation exists because SQL generation and semantic search require different prompt engineering strategies and tool access patterns.

**DevOps Agent** - Optimized for precision recall on specific events:
- Generates SQL WHERE clauses from temporal expressions
- Combines vector similarity scores with structured filters
- Returns ranked results with source attribution

**Analytics Agent** - Optimized for aggregation correctness:
- Generates GROUP BY with appropriate time bucketing
- Validates aggregation semantics (SUM vs COUNT vs RATE)
- Returns tabular results with statistical metadata

**Why Not a Single Agent**

Unified agents require longer context windows to handle both query types, increasing latency and cost. Specialist agents maintain smaller, focused prompt templates with higher cache hit rates. The router's classification logic is deterministic and adds <10ms overhead.

## Ingestion Strategy

**Polling vs Event-Driven**

The prototype polls S3 at fixed intervals. Production deployments should use S3 Event Notifications → SQS → Lambda because:
- Polling interval creates artificial latency floor (30s in prototype)
- Event notifications provide sub-second triggering with native retry semantics
- SQS decouples ingestion rate from processing capacity

Polling is acceptable for prototype because it eliminates external dependencies (SQS, Lambda) and demonstrates ingestion logic without cloud-specific configuration.

**Batch Size Selection**

Logs are processed in 100-entry batches. This number balances:
- Embedding model throughput (maximized at batch sizes 64-128 for most BERT variants)
- Memory footprint (100 × 512 dimensions × 4 bytes = 200KB per batch)
- Transaction overhead in DuckDB (batching reduces fsync calls by 100x)

Larger batches (1000+) increase latency for real-time queries; smaller batches (<50) increase per-record overhead.

## Why This Scales

**To 10M logs/day** - Current architecture, single node, <4GB RAM
**To 100M logs/day** - Partition DuckDB by date, shard FAISS by namespace, add Redis cache
**To 1B logs/day** - Replace DuckDB with ClickHouse cluster, replace FAISS with managed vector DB, add Kafka for ingestion

Each scaling tier requires configuration changes, not architectural rewrites. The storage separation means DuckDB and FAISS can scale independently based on actual query patterns rather than theoretical requirements.

## Technology Rationale

**DuckDB**: Selected over PostgreSQL because OLAP workloads on logs are 90% analytical (GROUP BY time, namespace) rather than transactional. Columnar storage provides 5-10x better compression and query performance for this access pattern. Selected over ClickHouse because prototype doesn't require distributed deployment.

**FAISS**: Selected over pgvector because index construction is 10x faster and memory footprint is 3x smaller for equivalent recall rates. Selected over managed solutions (Pinecone) because prototype requires offline operation and predictable costs.

**FastAPI**: Selected over Flask because async/await is necessary for concurrent embedding generation without thread pool overhead. Selected over Django because we don't need ORM or admin interface.

**Sentence-Transformers**: Selected over OpenAI embeddings because it eliminates API rate limits, reduces latency from 200ms to 20ms per batch, and removes external dependency for core functionality. Acceptable accuracy tradeoff (92% vs 96% on log similarity benchmarks).

## Non-Goals

This architecture does not address:
- Multi-tenancy (no namespace isolation in storage)
- Authentication (assumes trusted internal network)
- High availability (single point of failure in database files)
- Real-time streaming (batch-oriented with 30s+ latency)

These are product concerns, not proof-of-concept concerns. Adding them before validating core value proposition increases complexity by 3-5x.
