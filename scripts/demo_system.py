#!/usr/bin/env python3
"""
Full system demonstration without requiring OpenAI API key.

Demonstrates:
1. Log ingestion and normalization
2. Dual storage (DuckDB + FAISS)
3. Agent routing logic
4. Complete end-to-end flow

This is the execution log capture for external review.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.ingestion.log_normalizer import LogNormalizer
from src.storage.duckdb_store import DuckDBStore
from src.storage.faiss_index import FAISSIndex
from src.agents.agent_router import AgentRouter
from src.logging_config import get_logger


logger = get_logger("DEMO")


# Sample K8s logs in various formats
SAMPLE_LOGS = [
    # Fluentd format - OOMKilled error
    json.dumps({
        "log": "ERROR OOMKilled: container exceeded memory limit (512Mi)\n",
        "stream": "stderr",
        "time": "2024-01-15T10:30:45.123456Z",
        "kubernetes": {
            "namespace_name": "production",
            "pod_name": "api-server-abc123",
            "container_name": "api",
            "host": "node-01",
            "labels": {"app": "api-service"}
        }
    }),
    # Docker format - connection timeout
    json.dumps({
        "log": "2024-01-15 10:31:12 ERROR Connection timeout to database at postgres:5432\n",
        "stream": "stderr",
        "time": "2024-01-15T10:31:12.456Z"
    }),
    # Fluentd format - another OOM
    json.dumps({
        "log": "Fatal error: out of memory, process killed\n",
        "stream": "stderr",
        "time": "2024-01-15T10:32:05.789Z",
        "kubernetes": {
            "namespace_name": "production",
            "pod_name": "worker-xyz789",
            "container_name": "worker",
            "host": "node-02",
            "labels": {"app": "background-worker"}
        }
    }),
    # CRI format - normal operation
    json.dumps({
        "log": "2024-01-15T10:33:00.000Z INFO Application started successfully\n",
        "stream": "stdout",
        "time": "2024-01-15T10:33:00.000Z",
        "kubernetes": {
            "namespace_name": "production",
            "pod_name": "api-server-abc123",
            "container_name": "api"
        }
    }),
    # Generic JSON - application log
    json.dumps({
        "timestamp": "2024-01-15T10:34:00Z",
        "level": "WARN",
        "message": "Database connection pool at 90% capacity"
    }),
    # Plaintext log (fallback)
    "ERROR: Failed to connect to redis cluster",
    # Another Fluentd OOM for pattern detection
    json.dumps({
        "log": "ERROR: Container memory limit exceeded, OOMKilled\n",
        "stream": "stderr",
        "time": "2024-01-15T10:35:00.000Z",
        "kubernetes": {
            "namespace_name": "staging",
            "pod_name": "test-pod-def",
            "container_name": "test"
        }
    }),
]


def demo_ingestion():
    """Step 1: Log ingestion and normalization."""
    logger.info("=" * 60)
    logger.info("STEP 1: Log Ingestion & Normalization")
    logger.info("=" * 60)
    
    normalizer = LogNormalizer()
    
    logger.info("Received S3 events", count=len(SAMPLE_LOGS), source="simulated")
    
    normalized_logs = []
    for i, raw_log in enumerate(SAMPLE_LOGS, 1):
        normalized = normalizer.normalize(raw_log)
        if normalized:
            normalized_logs.append(normalized)
            logger.info(
                f"Normalized log entry",
                log_id=i,
                format=normalized.source_format,
                level=normalized.level.value,
                pod=normalized.pod_name or "N/A",
                namespace=normalized.namespace or "N/A"
            )
        else:
            logger.error(f"Failed to normalize log", log_id=i)
    
    success_rate = len(normalized_logs) / len(SAMPLE_LOGS) * 100
    logger.info(
        "Normalization complete",
        total=len(SAMPLE_LOGS),
        success=len(normalized_logs),
        failed=len(SAMPLE_LOGS) - len(normalized_logs),
        success_rate=f"{success_rate:.1f}%"
    )
    
    return normalized_logs


def demo_storage(normalized_logs):
    """Step 2: Dual storage writes (DuckDB + FAISS)."""
    logger.info("=" * 60)
    logger.info("STEP 2: Dual Storage Layer")
    logger.info("=" * 60)
    
    # Use fresh storage for demo (reset on each run)
    demo_dir = Path(__file__).parent.parent / "data" / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    
    db_path = str(demo_dir / "demo.duckdb")
    faiss_path = str(demo_dir / "demo.faiss")
    
    # Clean up previous demo run for idempotent execution
    import os
    for file in [db_path, faiss_path, faiss_path.replace(".faiss", "_metadata.pkl")]:
        if os.path.exists(file):
            os.remove(file)
    
    logger.info("Initializing fresh storage", mode="reset", reason="idempotent_demo")
    
    # Initialize stores
    duckdb_store = DuckDBStore(db_path)
    faiss_index = FAISSIndex(faiss_path)
    
    # Convert to dict format
    log_dicts = [log.to_dict() for log in normalized_logs]
    
    # Write to DuckDB (analytics)
    logger.info("Writing to analytics store", engine="DuckDB")
    rows_written = duckdb_store.insert_logs(log_dicts)
    logger.info("Analytics write complete", rows=rows_written, engine="DuckDB")
    
    # Verify DuckDB write
    results = duckdb_store.query("SELECT COUNT(*) as count FROM logs")
    total_logs = results[0]['count']
    logger.info("Analytics verification", total_logs=total_logs, engine="DuckDB")
    
    # Get auto-generated IDs from DuckDB
    id_results = duckdb_store.query("SELECT id, message FROM logs ORDER BY id")
    log_ids = [row['id'] for row in id_results]
    messages = [row['message'] for row in id_results]
    
    # Write to FAISS (semantic search)
    logger.info("Writing to vector store", engine="FAISS", dimension=384)
    faiss_index.add_embeddings(messages, log_ids)
    logger.info(
        "Vector write complete",
        vectors=faiss_index.index.ntotal,
        engine="FAISS"
    )
    
    # Test semantic search
    logger.info("Testing semantic search", query="memory error")
    search_results = faiss_index.search("memory error", k=3)
    logger.info(
        "Semantic search results",
        query="memory error",
        matches=len(search_results),
        top_ids=[log_id for log_id, _ in search_results[:3]]
    )
    
    # Display top matches
    for i, (log_id, similarity) in enumerate(search_results[:3], 1):
        # Get the actual log message
        msg_result = duckdb_store.query(f"SELECT message, level, pod FROM logs WHERE id = {log_id}")
        if msg_result:
            log_info = msg_result[0]
            logger.info(
                f"Match {i}",
                log_id=log_id,
                similarity=f"{similarity:.4f}",
                message_preview=log_info['message'][:80] + "..." if len(log_info['message']) > 80 else log_info['message'],
                level=log_info['level'],
                pod=log_info['pod'] or "N/A"
            )
    
    duckdb_store.close()
    return db_path, faiss_path


def demo_agent_routing():
    """Step 3: Agent routing decisions (no LLM calls)."""
    logger.info("=" * 60)
    logger.info("STEP 3: AI Agent Routing")
    logger.info("=" * 60)
    
    # Initialize router (no LLM needed for routing logic)
    router = AgentRouter(llm=None)
    
    test_queries = [
        # DevOps queries (troubleshooting)
        "Why did the api-server pod crash?",
        "Investigate OOMKilled failures in production",
        "Diagnose connection timeout errors",
        "What's causing CrashLoopBackOff?",
        
        # Analytics queries (aggregation)
        "How many errors occurred in the last hour?",
        "Show error rate by namespace",
        "Compare production vs staging failures",
        "What percentage of pods failed?",
    ]
    
    for query in test_queries:
        decision = router.route(query)
        logger.info(
            "Routing decision",
            query=query[:50] + "..." if len(query) > 50 else query,
            agent=decision.agent_type.value,
            confidence=f"{decision.confidence:.2f}",
            matched_patterns=len(decision.matched_patterns),
            reasoning=decision.reasoning
        )


def demo_complete_flow():
    """Step 4: Complete integration flow."""
    logger.info("=" * 60)
    logger.info("STEP 4: Complete Integration Flow")
    logger.info("=" * 60)
    
    logger.info("Simulating S3 event notification", bucket="k8s-logs", key="production/2024-01-15/logs.json")
    
    # Step 1: Ingestion
    normalized_logs = demo_ingestion()
    
    # Step 2: Storage
    db_path, faiss_path = demo_storage(normalized_logs)
    
    # Step 3: Routing
    demo_agent_routing()
    
    # Summary
    logger.info("=" * 60)
    logger.info("INTEGRATION FLOW COMPLETE")
    logger.info("=" * 60)
    logger.info(
        "System verification",
        logs_processed=len(normalized_logs),
        analytics_db=db_path,
        vector_index=faiss_path,
        status="READY"
    )
    logger.info("All components operational", subsystems="ingestion,storage,routing")


def main():
    """Execute full system demonstration."""
    print()  # Blank line for readability
    logger.info("Starting k8s-log-ai-orchestrator system demonstration")
    logger.info("This demonstration validates the complete end-to-end flow")
    print()
    
    try:
        demo_complete_flow()
        print()
        logger.info("✓ DEMONSTRATION COMPLETE")
        logger.info("System ready for architectural and functional review")
        return 0
    except Exception as e:
        logger.error(f"Demonstration failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
