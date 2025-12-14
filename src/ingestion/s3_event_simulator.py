"""S3 event simulator for local development.

Simulates S3 Event Notifications (s3:ObjectCreated:*) without requiring AWS infrastructure.
In production, replace this with actual SQS polling or Lambda triggers.
"""
import asyncio
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator, Optional
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent


@dataclass
class S3Event:
    """Mimics AWS S3 Event Notification structure."""
    
    bucket: str
    key: str
    size: int
    event_time: datetime
    etag: Optional[str] = None
    
    def to_aws_format(self) -> dict:
        """Convert to actual AWS S3 Event Notification JSON format."""
        return {
            "Records": [
                {
                    "eventVersion": "2.1",
                    "eventSource": "aws:s3",
                    "eventTime": self.event_time.isoformat(),
                    "eventName": "ObjectCreated:Put",
                    "s3": {
                        "bucket": {"name": self.bucket},
                        "object": {
                            "key": self.key,
                            "size": self.size,
                            "eTag": self.etag or "",
                        },
                    },
                }
            ]
        }


class LocalS3EventSimulator:
    """
    Watches a local directory and generates S3-like events for new files.
    
    Design: Uses filesystem watching rather than polling for lower latency.
    In production, this is replaced by SQS queue polling or Lambda invocation.
    """
    
    def __init__(self, watch_dir: str, bucket_name: str = "k8s-logs"):
        self.watch_dir = Path(watch_dir)
        self.bucket_name = bucket_name
        self.event_queue: asyncio.Queue[S3Event] = asyncio.Queue()
        self.observer: Optional[Observer] = None
        
    def start(self):
        """Start filesystem watcher in background thread."""
        handler = _FileCreationHandler(self.event_queue, self.bucket_name)
        self.observer = Observer()
        self.observer.schedule(handler, str(self.watch_dir), recursive=True)
        self.observer.start()
        
    def stop(self):
        """Stop filesystem watcher."""
        if self.observer:
            self.observer.stop()
            self.observer.join()
    
    async def stream_events(self) -> AsyncIterator[S3Event]:
        """
        Async generator yielding S3 events as files are created.
        
        This interface matches how you'd consume from SQS:
        ```python
        async for message in sqs_client.receive_messages():
            event = parse_s3_event(message.body)
        ```
        """
        while True:
            event = await self.event_queue.get()
            yield event


class _FileCreationHandler(FileSystemEventHandler):
    """Internal handler that converts filesystem events to S3 events."""
    
    def __init__(self, queue: asyncio.Queue, bucket_name: str):
        self.queue = queue
        self.bucket_name = bucket_name
        
    def on_created(self, event):
        """Called by watchdog when a file is created."""
        if isinstance(event, FileCreatedEvent) and not event.is_directory:
            # Filter out temporary files, hidden files, etc.
            if self._should_process(event.src_path):
                s3_event = self._to_s3_event(event.src_path)
                # Put into async queue - requires event loop
                asyncio.run_coroutine_threadsafe(
                    self.queue.put(s3_event),
                    asyncio.get_event_loop()
                )
    
    def _should_process(self, path: str) -> bool:
        """Filter out files we don't want to process."""
        path_obj = Path(path)
        
        # Ignore hidden files, temp files, non-log files
        if path_obj.name.startswith('.'):
            return False
        if path_obj.suffix in ['.tmp', '.swp', '.lock']:
            return False
        if path_obj.suffix not in ['.log', '.json', '.jsonl']:
            return False
            
        return True
    
    def _to_s3_event(self, file_path: str) -> S3Event:
        """Convert filesystem path to S3Event."""
        path = Path(file_path)
        stat = path.stat()
        
        return S3Event(
            bucket=self.bucket_name,
            key=path.name,  # In production, this would be full S3 key with prefixes
            size=stat.st_size,
            event_time=datetime.fromtimestamp(stat.st_mtime),
        )


class S3EventPoller:
    """
    Alternative implementation using polling instead of filesystem watching.
    
    Use this if you need behavior closer to production SQS polling,
    or if filesystem events are unreliable in your environment.
    """
    
    def __init__(self, watch_dir: str, bucket_name: str = "k8s-logs", 
                 poll_interval: int = 5):
        self.watch_dir = Path(watch_dir)
        self.bucket_name = bucket_name
        self.poll_interval = poll_interval
        self._seen_files: set[str] = set()
        
    async def stream_events(self) -> AsyncIterator[S3Event]:
        """Poll directory at fixed intervals, yield events for new files."""
        while True:
            current_files = set()
            
            for file_path in self.watch_dir.rglob('*'):
                if file_path.is_file():
                    file_key = str(file_path.relative_to(self.watch_dir))
                    current_files.add(file_key)
                    
                    # New file detected
                    if file_key not in self._seen_files:
                        stat = file_path.stat()
                        yield S3Event(
                            bucket=self.bucket_name,
                            key=file_key,
                            size=stat.st_size,
                            event_time=datetime.fromtimestamp(stat.st_mtime),
                        )
            
            self._seen_files = current_files
            await asyncio.sleep(self.poll_interval)


# Example usage for testing
async def main():
    """Demonstrate event simulation."""
    import tempfile
    
    with tempfile.TemporaryDirectory() as tmpdir:
        simulator = LocalS3EventSimulator(tmpdir)
        simulator.start()
        
        # Simulate file creation
        test_file = Path(tmpdir) / "test.log"
        test_file.write_text('{"log": "test message"}')
        
        # Wait for event
        async for event in simulator.stream_events():
            print(f"Event received: {event.bucket}/{event.key}")
            print(f"AWS format: {json.dumps(event.to_aws_format(), indent=2)}")
            break
        
        simulator.stop()


if __name__ == "__main__":
    asyncio.run(main())
