"""End-to-end integration test for the entire system.

Validates complete flow:
1. Log ingestion (simulated S3 events)
2. Normalization (multiple log formats)
3. Storage (DuckDB + FAISS)
4. Agent analysis (DevOps + Analytics)

This is the sanity check for production readiness.
"""
import asyncio
import json
import os
import tempfile
from pathlib import Path
from datetime import datetime

from src.ingestion.log_normalizer import LogNormalizer, NormalizedLog
from src.storage.duckdb_store import DuckDBStore
from src.storage.faiss_index import FAISSIndex
from src.agents.agent_router import AgentRouter
from src.agents.base_agent import OpenAILLM
from src.logging_config import get_logger


logger = get_logger("E2E_TEST")


# Sample log data representing real K8s scenarios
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
    # CRI format - successful operation
    json.dumps({
        "log": "INFO Request processed successfully in 45ms\n",
        "stream": "stdout",
        "time": "2024-01-15T10:33:00.123Z",
        "attrs": {
            "namespace": "production",
            "pod": "api-server-abc123"
        }
    }),
    # Generic JSON - warning
    json.dumps({
        "timestamp": "2024-01-15T10:34:15Z",
        "level": "warn",
        "message": "Deprecated API endpoint /v1/old accessed",
        "service": "api-gateway"
    }),
    # Plain text log
    "2024-01-15T10:35:00.000Z ERROR CrashLoopBackOff: pod restarted 5 times",
    # More OOM errors for pattern detection
    json.dumps({
        "log": "ERROR Container memory limit exceeded\n",
        "time": "2024-01-15T10:36:00Z",
        "kubernetes": {
            "namespace_name": "staging",
            "pod_name": "test-pod-def",
            "container_name": "app"
        }
    }),
]


async def test_log_normalization():
    """Test 1: Log normalization handles multiple formats."""
    logger.info("=" * 60)
    logger.info("TEST 1: Log Normalization")
    logger.info("=" * 60)
    
    normalizer = LogNormalizer()
    
    normalized_logs = []
    for i, raw_log in enumerate(SAMPLE_LOGS, 1):
        normalized = normalizer.normalize(raw_log)
        if normalized:
            normalized_logs.append(normalized)
            logger.info(
                f"Normalized log {i}",
                format=normalized.source_format,
                level=normalized.level.value,
                pod=normalized.pod_name or "N/A"
            )
        else:
            logger.error(f"Failed to normalize log {i}")
    
    success_rate = len(normalized_logs) / len(SAMPLE_LOGS) * 100
    logger.info(
        f"Normalization complete",
        total=len(SAMPLE_LOGS),
        success=len(normalized_logs),
        rate=f"{success_rate:.1f}%"
    )
    
    assert len(normalized_logs) > 0, "No logs were normalized"
    assert success_rate >= 90, f"Normalization rate too low: {success_rate}%"
    
    return normalized_logs


async def test_storage_writes(normalized_logs: list[NormalizedLog]):
    """Test 2: Storage layer writes to both DuckDB and FAISS."""
    logger.info("=" * 60)
    logger.info("TEST 2: Storage Layer")
    logger.info("=" * 60)
    
    # Use temporary files for test
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.duckdb")
        faiss_path = os.path.join(tmpdir, "test.faiss")
        
        # Initialize stores
        duckdb_store = DuckDBStore(db_path)
        faiss_index = FAISSIndex(faiss_path)
        
        # Convert to dict format for DuckDB
        log_dicts = [log.to_dict() for log in normalized_logs]
        
        # Write to DuckDB
        rows_written = duckdb_store.insert_logs(log_dicts)
        logger.info(f"DuckDB write complete", rows=rows_written)
        
        assert rows_written == len(normalized_logs), "Not all logs written to DuckDB"
        
        # Query back from DuckDB
        results = duckdb_store.query("SELECT COUNT(*) as count FROM logs")
        count = results[0]['count']
        logger.info(f"DuckDB verification", stored_logs=count)
        
        assert count == len(normalized_logs), "Log count mismatch in DuckDB"
        
        # Write to FAISS
        messages = [log.message for log in normalized_logs]
        # Use simple sequential IDs for test
        log_ids = list(range(1, len(messages) + 1))
        
        faiss_index.add_embeddings(messages, log_ids)
        logger.info(f"FAISS index complete", vectors=faiss_index.index.ntotal)
        
        assert faiss_index.index.ntotal == len(normalized_logs), "Not all vectors indexed"
        
        # Test semantic search
        search_results = faiss_index.search("memory error", k=3)
        logger.info(
            f"FAISS search test",
            query="memory error",
            results=len(search_results)
        )
        
        assert len(search_results) > 0, "Semantic search returned no results"
        
        # Cleanup
        duckdb_store.close()
        faiss_index.close()
        
        logger.info("Storage layer tests passed ✓")
        
        return db_path, faiss_path


async def test_devops_agent(normalized_logs: list[NormalizedLog]):
    """Test 3: DevOps agent analyzes logs and provides remediation."""
    logger.info("=" * 60)
    logger.info("TEST 3: DevOps Agent Analysis")
    logger.info("=" * 60)
    
    # Check if OpenAI API key is available
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        logger.warning("OPENAI_API_KEY not set - skipping agent tests")
        logger.info("Set OPENAI_API_KEY to test AI agents")
        return
    
    try:
        llm = OpenAILLM(api_key=api_key, model="gpt-4-turbo-preview")
        router = AgentRouter(llm=llm)
        
        # Convert normalized logs to dict format
        log_dicts = [
            {
                "timestamp": log.timestamp.isoformat(),
                "namespace": log.namespace,
                "pod_name": log.pod_name,
                "level": log.level.value,
                "message": log.message,
            }
            for log in normalized_logs
        ]
        
        # Test DevOps agent with failure analysis query
        result = await router.process(
            query="Analyze these logs and identify failure patterns",
            context={"logs": log_dicts}
        )
        
        logger.info(
            f"DevOps analysis complete",
            agent=result['agent'],
            patterns_found=len(result.get('failure_patterns', []))
        )
        
        # Verify structure
        assert result['agent'] == 'DevOpsAgent', "Wrong agent selected"
        assert 'root_cause' in result, "Missing root cause analysis"
        assert 'remediation_steps' in result, "Missing remediation steps"
        assert len(result['remediation_steps']) > 0, "No remediation steps provided"
        
        logger.info(f"Root cause identified: {result['root_cause'][:100]}...")
        logger.info(f"Remediation steps: {len(result['remediation_steps'])} actions")
        
        logger.info("DevOps agent test passed ✓")
        
        return result
        
    except Exception as e:
        logger.error(f"DevOps agent test failed", error=str(e))
        raise


async def test_analytics_agent():
    """Test 4: Analytics agent generates SQL and explains results."""
    logger.info("=" * 60)
    logger.info("TEST 4: Analytics Agent SQL Generation")
    logger.info("=" * 60)
    
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        logger.warning("OPENAI_API_KEY not set - skipping analytics agent test")
        return
    
    try:
        # Use temporary DuckDB for testing
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "analytics.duckdb")
            store = DuckDBStore(db_path)
            
            # Insert some test data
            test_data = [
                {
                    "timestamp": datetime.now().isoformat(),
                    "namespace": "production",
                    "pod_name": "api-1",
                    "level": "ERROR",
                    "message": "Test error",
                }
            ]
            store.insert_logs(test_data)
            
            llm = OpenAILLM(api_key=api_key)
            router = AgentRouter(llm=llm, sql_store=store)
            
            # Test analytics query
            result = await router.process(
                query="How many logs are in the database?",
                context={"execute": True}
            )
            
            logger.info(
                f"Analytics query complete",
                agent=result['agent'],
                rows=result.get('row_count', 0)
            )
            
            # Verify structure
            assert result['agent'] == 'AnalyticsAgent', "Wrong agent selected"
            assert 'sql' in result, "Missing SQL query"
            assert 'summary' in result, "Missing result summary"
            
            logger.info(f"Generated SQL: {result['sql']}")
            logger.info(f"Summary: {result['summary'][:100]}...")
            
            store.close()
            
            logger.info("Analytics agent test passed ✓")
            
            return result
            
    except Exception as e:
        logger.error(f"Analytics agent test failed", error=str(e))
        raise


async def test_complete_flow():
    """Test 5: Complete end-to-end flow."""
    logger.info("=" * 60)
    logger.info("TEST 5: Complete Integration Flow")
    logger.info("=" * 60)
    
    # Step 1: Normalize logs
    normalized = await test_log_normalization()
    
    # Step 2: Store logs
    await test_storage_writes(normalized)
    
    # Step 3: DevOps analysis
    devops_result = await test_devops_agent(normalized)
    
    # Step 4: Analytics query
    analytics_result = await test_analytics_agent()
    
    logger.info("=" * 60)
    logger.info("ALL TESTS PASSED ✓")
    logger.info("=" * 60)
    
    return {
        "logs_processed": len(normalized),
        "devops_analysis": devops_result is not None,
        "analytics_query": analytics_result is not None,
    }


async def main():
    """Run all integration tests."""
    logger.info("Starting end-to-end integration tests")
    logger.info("This validates the complete system flow\n")
    
    try:
        results = await test_complete_flow()
        
        logger.info("\n" + "=" * 60)
        logger.info("INTEGRATION TEST SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Logs processed: {results['logs_processed']}")
        logger.info(f"DevOps agent: {'✓ PASS' if results['devops_analysis'] else '⨯ SKIP (no API key)'}")
        logger.info(f"Analytics agent: {'✓ PASS' if results['analytics_query'] else '⨯ SKIP (no API key)'}")
        logger.info("=" * 60)
        
        if not os.getenv("OPENAI_API_KEY"):
            logger.warning("\nNote: Set OPENAI_API_KEY environment variable to test AI agents")
        
        return 0
        
    except Exception as e:
        logger.error(f"Integration test failed: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code)
