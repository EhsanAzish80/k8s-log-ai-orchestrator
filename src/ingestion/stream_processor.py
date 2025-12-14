"""Stream processor that coordinates ingestion pipeline.

Orchestrates the flow from S3 events → parsing → storage (DuckDB + FAISS).
Designed for easy extension to AWS Kinesis or Kafka Streams.
"""
import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Optional
import aioboto3

from src.ingestion.s3_event_simulator import S3Event, LocalS3EventSimulator
from src.ingestion.log_normalizer import BatchNormalizer, NormalizedLog
from src.config import settings
from src.logging_config import get_logger, TimedOperation


# Storage abstractions (Protocol classes define interface without implementation)
# This allows swapping storage backends without changing processor logic

class AnalyticsStore(Protocol):
    """Interface for analytics storage (DuckDB, ClickHouse, Snowflake, etc.)."""
    
    async def write_batch(self, logs: list[NormalizedLog]) -> int:
        """Write batch of logs. Returns number of rows written."""
        ...
    
    async def close(self) -> None:
        """Cleanup resources."""
        ...


class VectorStore(Protocol):
    """Interface for vector storage (FAISS, Pinecone, Weaviate, etc.)."""
    
    async def index_batch(self, logs: list[NormalizedLog]) -> int:
        """Generate embeddings and index logs. Returns number of vectors indexed."""
        ...
    
    async def close(self) -> None:
        """Cleanup resources."""
        ...


@dataclass
class ProcessingMetrics:
    """Metrics for monitoring pipeline health."""
    
    events_received: int = 0
    logs_parsed: int = 0
    logs_failed: int = 0
    logs_written_analytics: int = 0
    logs_written_vector: int = 0
    batches_processed: int = 0
    
    def log_summary(self):
        """Print human-readable summary."""
        print(f"\n=== Processing Metrics ===")
        print(f"Events received: {self.events_received}")
        print(f"Logs parsed: {self.logs_parsed}")
        print(f"Logs failed: {self.logs_failed}")
        print(f"Written to analytics: {self.logs_written_analytics}")
        print(f"Written to vector store: {self.logs_written_vector}")
        print(f"Batches processed: {self.batches_processed}")
        print(f"Success rate: {self.logs_parsed / max(1, self.events_received) * 100:.1f}%")


class StreamProcessor:
    """
    Core pipeline orchestrator.
    
    Design principles:
    1. Fail-fast on S3 fetch errors (retry with backoff)
    2. Graceful degradation on parse errors (skip bad logs)
    3. Parallel writes to both stores (don't block on slow vector indexing)
    4. Batch-oriented for throughput (configurable batch size)
    
    Extension path to Kinesis:
    - Replace S3EventSimulator with Kinesis consumer
    - Replace file reads with record.data deserialization
    - Add checkpointing logic for Kinesis shard iterator
    """
    
    def __init__(
        self,
        analytics_store: AnalyticsStore,
        vector_store: VectorStore,
        batch_size: int = 100,
        max_retries: int = 3,
    ):
        self.analytics_store = analytics_store
        self.vector_store = vector_store
        self.batch_size = batch_size
        self.max_retries = max_retries
        
        self.normalizer = BatchNormalizer()
        self.metrics = ProcessingMetrics()
        self.logger = get_logger("INGESTION")
        
        # S3 client for downloading log files
        self.s3_session = aioboto3.Session(
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
        )
    
    async def process_stream(self, event_source: LocalS3EventSimulator):
        """
        Main processing loop.
        
        Consumes events from source, batches them, processes, and writes to stores.
        Runs until explicitly stopped or fatal error occurs.
        """
        self.logger.info("Stream processor started", batch_size=self.batch_size)
        
        try:
            async for event in event_source.stream_events():
                await self._process_event(event)
        except KeyboardInterrupt:
            self.logger.info("Shutdown signal received")
        finally:
            await self._shutdown()
    
    async def _process_event(self, event: S3Event):
        """Process a single S3 event."""
        self.metrics.events_received += 1
        
        try:
            # Fetch log file from S3 (or local filesystem in simulation mode)
            raw_content = await self._fetch_log_file(event)
            
            # Split into individual log lines
            log_lines = self._split_log_lines(raw_content)
            
            # Process in batches for efficiency
            for batch_start in range(0, len(log_lines), self.batch_size):
                batch = log_lines[batch_start:batch_start + self.batch_size]
                await self._process_batch(batch)
                
        except Exception as e:
            self.logger.error(
                f"Event processing failed",
                event=f"{event.bucket}/{event.key}",
                error=str(e)
            )
            # Don't crash the processor - log and continue
    
    async def _fetch_log_file(self, event: S3Event) -> bytes:
        """
        Fetch log file content from S3 with retry logic.
        
        In local simulation mode, reads from filesystem.
        In production, fetches from actual S3.
        """
        for attempt in range(self.max_retries):
            try:
                # Check if this is local file (development) or S3 (production)
                if settings.s3_endpoint_url.startswith('http://localhost'):
                    # Local simulation - read from filesystem
                    # Assumes event.key is relative path from watch directory
                    file_path = Path(f"./data/sample_logs/{event.key}")
                    if file_path.exists():
                        return file_path.read_bytes()
                    else:
                        raise FileNotFoundError(f"Local file not found: {file_path}")
                else:
                    # Production - fetch from S3
                    async with self.s3_session.client(
                        's3', 
                        endpoint_url=settings.s3_endpoint_url
                    ) as s3:
                        response = await s3.get_object(
                            Bucket=event.bucket,
                            Key=event.key
                        )
                        return await response['Body'].read()
                        
            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise
                # Exponential backoff
                await asyncio.sleep(2 ** attempt)
        
        raise RuntimeError(f"Failed to fetch {event.bucket}/{event.key} after {self.max_retries} attempts")
    
    def _split_log_lines(self, content: bytes) -> list[str]:
        """
        Split log file into individual lines.
        
        Handles both newline-delimited JSON and plain text logs.
        """
        text = content.decode('utf-8', errors='replace')
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return lines
    
    async def _process_batch(self, raw_logs: list[str]):
        """
        Process a batch of raw log lines.
        
        Steps:
        1. Normalize to canonical schema
        2. Write to analytics store (DuckDB)
        3. Write to vector store (FAISS)
        
        Design: Steps 2 and 3 run in parallel for lower latency.
        """
        self.metrics.batches_processed += 1
        
        # Normalize logs
        normalized = self.normalizer.normalize_batch(raw_logs)
        
        self.metrics.logs_parsed += len(normalized)
        self.metrics.logs_failed += len(raw_logs) - len(normalized)
        
        if not normalized:
            self.logger.warning(
                "Batch normalization failed",
                raw_count=len(raw_logs),
                valid_count=0
            )
            return
        
        # Write to both stores in parallel
        # Analytics writes are fast (INSERT), vector writes are slow (embedding generation)
        # Running in parallel prevents vector indexing from blocking analytics
        analytics_task = asyncio.create_task(self._write_to_analytics(normalized))
        vector_task = asyncio.create_task(self._write_to_vector(normalized))
        
        try:
            analytics_count, vector_count = await asyncio.gather(
                analytics_task, 
                vector_task,
                return_exceptions=False  # Raise first exception immediately
            )
            
            self.metrics.logs_written_analytics += analytics_count
            self.metrics.logs_written_vector += vector_count
            
            self.logger.info(
                "Batch processed",
                normalized=len(normalized),
                analytics_written=analytics_count,
                vector_written=vector_count
            )
            
        except Exception as e:
            self.logger.error("Batch write failed", error=str(e))
            # Attempt to write to at least one store if the other fails
            # This is a pragmatic choice: better to have partial data than none
    
    async def _write_to_analytics(self, logs: list[NormalizedLog]) -> int:
        """Write to analytics store with error handling."""
        try:
            return await self.analytics_store.write_batch(logs)
        except Exception as e:
            print(f"Analytics store write failed: {e}")
            return 0
    
    async def _write_to_vector(self, logs: list[NormalizedLog]) -> int:
        """Write to vector store with error handling."""
        try:
            return await self.vector_store.index_batch(logs)
        except Exception as e:
            print(f"Vector store write failed: {e}")
            return 0
    
    async def _shutdown(self):
        """Cleanup resources and print final metrics."""
        self.logger.info("Shutting down stream processor")
        
        await self.analytics_store.close()
        await self.vector_store.close()
        
        self.logger.info(
            "Final metrics",
            events=self.metrics.events_received,
            parsed=self.metrics.logs_parsed,
            failed=self.metrics.logs_failed,
            analytics_written=self.metrics.logs_written_analytics,
            vector_written=self.metrics.logs_written_vector,
            batches=self.metrics.batches_processed
        )
        self.metrics.log_summary()


# Concrete implementations of storage interfaces

class DuckDBAnalyticsStore:
    """DuckDB implementation of AnalyticsStore protocol."""
    
    def __init__(self, db_path: str = None):
        from src.storage.duckdb_store import DuckDBStore
        self.store = DuckDBStore(db_path)
    
    async def write_batch(self, logs: list[NormalizedLog]) -> int:
        """Convert normalized logs to DuckDB format and insert."""
        # DuckDB operations are synchronous, run in executor to avoid blocking
        loop = asyncio.get_event_loop()
        
        def sync_write():
            log_dicts = [log.to_dict() for log in logs]
            return self.store.insert_logs(log_dicts)
        
        return await loop.run_in_executor(None, sync_write)
    
    async def close(self) -> None:
        """Close database connection."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self.store.close)


class FAISSVectorStore:
    """FAISS implementation of VectorStore protocol."""
    
    def __init__(self, index_path: str = None):
        from src.storage.faiss_index import FAISSIndex
        self.index = FAISSIndex(index_path)
    
    async def index_batch(self, logs: list[NormalizedLog]) -> int:
        """Generate embeddings and add to FAISS index."""
        loop = asyncio.get_event_loop()
        
        def sync_index():
            # Extract messages and IDs (assuming logs have been written to DuckDB first)
            messages = [log.message for log in logs]
            # For prototype, use hash of message as ID
            # In production, this would be actual DuckDB row ID
            log_ids = [hash(log.message) % (10 ** 9) for log in logs]
            
            self.index.add_embeddings(messages, log_ids)
            return len(messages)
        
        return await loop.run_in_executor(None, sync_index)
    
    async def close(self) -> None:
        """Save index to disk."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self.index.close)


# CLI for running the processor
async def main():
    """Run processor in local development mode."""
    import sys
    
    # Setup stores
    analytics = DuckDBAnalyticsStore()
    vector = FAISSVectorStore()
    
    # Setup event source (local filesystem watcher)
    watch_dir = sys.argv[1] if len(sys.argv) > 1 else "./data/sample_logs"
    event_source = LocalS3EventSimulator(watch_dir)
    event_source.start()
    
    # Create and run processor
    processor = StreamProcessor(
        analytics_store=analytics,
        vector_store=vector,
        batch_size=settings.batch_size,
    )
    
    try:
        await processor.process_stream(event_source)
    finally:
        event_source.stop()


if __name__ == "__main__":
    asyncio.run(main())
