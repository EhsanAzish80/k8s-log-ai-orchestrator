"""S3 event watcher for new log files.

Polls S3 bucket for new objects and triggers ingestion pipeline.
"""
import asyncio
from datetime import datetime
from typing import Optional

import aioboto3
from src.config import settings


class S3LogWatcher:
    """Watches S3 bucket for new log files and triggers processing."""

    def __init__(self, bucket: Optional[str] = None):
        """Initialize S3 watcher."""
        self.bucket = bucket or settings.s3_bucket_name
        self.session = aioboto3.Session(
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
        )
        self._last_check = datetime.utcnow()

    async def watch(self, interval_seconds: int = 30):
        """
        Poll S3 for new objects at regular intervals.

        In production, use S3 Event Notifications -> SQS -> Lambda pattern.
        This is a simplified polling approach for the prototype.
        """
        while True:
            try:
                new_objects = await self._list_new_objects()
                for obj in new_objects:
                    print(f"New log file detected: {obj['Key']}")
                    # TODO: Trigger ingestion pipeline
                    # await self.process_log_file(obj)

                self._last_check = datetime.utcnow()
                await asyncio.sleep(interval_seconds)

            except Exception as e:
                print(f"Error in S3 watcher: {e}")
                await asyncio.sleep(interval_seconds)

    async def _list_new_objects(self) -> list:
        """List objects modified since last check."""
        async with self.session.client(
            "s3", endpoint_url=settings.s3_endpoint_url
        ) as s3_client:
            response = await s3_client.list_objects_v2(Bucket=self.bucket)

            objects = response.get("Contents", [])
            new_objects = [
                obj
                for obj in objects
                if obj["LastModified"].replace(tzinfo=None) > self._last_check
            ]

            return new_objects

    async def download_log(self, key: str) -> bytes:
        """Download a single log file from S3."""
        async with self.session.client(
            "s3", endpoint_url=settings.s3_endpoint_url
        ) as s3_client:
            response = await s3_client.get_object(Bucket=self.bucket, Key=key)
            return await response["Body"].read()
