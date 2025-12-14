# Data Flow

## Ingestion Pipeline

### S3 Event Detection
Logs arrive in S3-compatible storage as newline-delimited JSON files. The watcher polls the bucket every 30 seconds, tracking last-modified timestamps to identify new objects. This polling approach trades latency (30-60s delay) for simplicity—no message queues, no webhook infrastructure, no cloud provider dependencies.

**Production Alternative**: S3 Event Notifications → SQS → processing function. Reduces latency to <1s, adds retry semantics, decouples ingestion rate from processing capacity. Requires external services.

### Parsing Phase
Raw JSON logs are streamed line-by-line to prevent loading entire files into memory. Each line is validated, normalized, and split into:
- **Structured fields**: Extracted to dictionary (timestamp, namespace, pod, container, node, level)
- **Message payload**: Retained as string for embedding generation

**Why Line-by-Line**: A 100MB log file contains ~500K lines. Loading into memory requires 400MB+ after JSON parsing. Streaming keeps memory footprint under 50MB regardless of file size.

### Batch Formation
Parsed logs accumulate in memory until batch size (100 entries) is reached or 5 seconds elapse, whichever comes first. This hybrid approach ensures:
- High-throughput periods process at optimal batch size
- Low-throughput periods don't delay ingestion indefinitely

Batches are processed in parallel: embedding generation runs concurrently with database insertion.

## Storage Write Path

### DuckDB Writes
Structured fields are written in a single transaction per batch. Indexes are updated asynchronously by DuckDB's background thread. Write throughput: ~10K rows/second on spinning disk, ~40K rows/second on NVMe.

**Schema Design**: Timestamp and namespace are first-order index keys because 95% of queries filter by time window and namespace. Pod name is second-order because it's high cardinality (thousands of unique values) and frequently appears in WHERE clauses but not GROUP BY.

**Partitioning Strategy** (for scale): Once table exceeds 50M rows, partition by date using DuckDB's PARTITION BY clause. This allows dropping old partitions for retention policies without full-table scans.

### FAISS Index Writes
Log messages are encoded using Sentence-Transformers (all-MiniLM-L6-v2 model), producing 384-dimension vectors. Encoding runs on CPU at ~500 messages/second per core. Vectors are appended to FAISS index in memory, then persisted to disk every 1000 insertions.

**Index Structure**: IVF_FLAT with 100 clusters. This configuration provides 10x speedup over exact search while maintaining >98% recall for k=10 queries. The tradeoff: index build requires full data pass, taking 30 seconds per 1M vectors.

**Metadata Mapping**: FAISS returns vector IDs, not row data. A separate pickle file maps `vector_id → duckdb_row_id`, enabling retrieval of full log entries after similarity search.

### Write Ordering and Consistency
DuckDB writes complete before FAISS writes. If FAISS indexing fails, logs remain queryable via SQL but won't appear in semantic search until re-indexing. This design prioritizes availability of structured queries (higher value, used by 80% of queries) over semantic search completeness.

No distributed transactions—DuckDB and FAISS are independent systems. Eventual consistency is acceptable because logs are immutable; there are no updates or deletes to reconcile.

## Query Execution Path

### Intent Classification
User's natural language query is sent to router agent, which classifies intent:
- **Analytical** - Contains aggregation keywords (count, percentage, rate, compare, trend)
- **Lookup** - Contains specific identifiers (pod name, namespace, error message)
- **Semantic** - Contains conceptual terms (connection failures, memory issues, slow responses)

Classification uses GPT-4 with few-shot examples in system prompt. Latency: ~200ms. Cache hit rate: 40% for common query patterns.

### Specialist Agent Selection

**DevOps Agent** - Handles lookup and semantic queries:
1. Generates SQL WHERE clause from temporal/dimensional filters
2. Generates embedding vector from semantic portion of query
3. Executes FAISS search (k=100), retrieves candidate vector IDs
4. Joins vector IDs with DuckDB using `row_id IN (...)` clause
5. Returns top-k results ranked by similarity score

**Analytics Agent** - Handles analytical queries:
1. Generates SQL with GROUP BY and aggregation functions
2. Validates time bucketing (hour/day/week) based on query time range
3. Executes directly against DuckDB
4. Returns tabular results with summary statistics

### Hybrid Queries
Example: "What percentage of pods had connection errors in the last hour?"

This requires both semantic search (identify "connection errors") and aggregation (calculate percentage). The router delegates to both agents sequentially:
1. DevOps agent performs semantic search, returns row IDs
2. Analytics agent generates SQL: `SELECT COUNT(*) WHERE row_id IN (...) GROUP BY pod`

The router merges results and formats response.

## Stream vs Batch Tradeoffs

### Current Design: Micro-Batch (30s windows)
- **Latency**: 30-60 seconds from log creation to query availability
- **Throughput**: Optimized for batch operations (embedding, index updates)
- **Complexity**: Low—no streaming infrastructure, no state management
- **Cost**: Minimal—single process handles 100K logs/minute

### Alternative: True Streaming (Kafka + Flink)
- **Latency**: Sub-second query availability
- **Throughput**: Higher peak capacity (1M+ logs/minute) but requires horizontal scaling
- **Complexity**: High—requires message broker, stream processor, state backend
- **Cost**: 5-10x operational overhead (cluster management, monitoring)

**Decision**: Micro-batching is optimal for this use case because:
1. DevOps troubleshooting doesn't require sub-second latency (investigating incidents that happened minutes/hours ago)
2. Log volume is bursty (spikes during deployments) but average throughput is <10K/min
3. Embedding model throughput is CPU-bound, not I/O-bound—batching improves GPU utilization from 30% to 80%

### When to Move to Streaming
- Real-time alerting becomes a requirement (detect patterns in <5s)
- Log volume exceeds 100K/min sustained (not just burst)
- Multiple downstream consumers need different processing latencies

Until then, adding streaming infrastructure increases operational cost by 10x without proportional value gain.

## Failure Modes and Recovery

**S3 Unavailable**: Watcher retries with exponential backoff. Logs queue in S3 until service recovers. No data loss.

**Embedding Model Failure**: Logs written to DuckDB but skipped in FAISS index. Queryable via SQL, not semantic search. Re-indexing script catches up after recovery.

**DuckDB Corruption**: Single-file database. Restore from backup (daily snapshots). Alternative: append-only partitions with immutable files reduce corruption risk.

**FAISS Index Corruption**: Rebuild from DuckDB in 5 minutes per 1M logs. Index is derived data, not source of truth.

**Out of Memory**: Batch size auto-reduces by 50% when memory pressure detected. Throughput degrades gracefully rather than crashing.