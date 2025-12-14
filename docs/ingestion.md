# Ingestion Pipeline Usage

## Quick Start

### 1. Run the Stream Processor

Watch a directory for new log files and process them:

```bash
# Start processor watching the sample logs directory
python -m src.ingestion.stream_processor ./data/sample_logs

# Or specify custom directory
python -m src.ingestion.stream_processor /path/to/your/logs
```

### 2. Add Log Files

Drop log files into the watched directory:

```bash
# Copy sample logs
cp examples/k8s-logs/*.log ./data/sample_logs/

# Or generate test logs
echo '{"log":"ERROR Database connection failed\n","stream":"stderr","time":"2024-01-15T10:30:45Z","kubernetes":{"namespace_name":"production","pod_name":"api-abc"}}' > ./data/sample_logs/test.log
```

The processor will:
1. Detect new files via filesystem events
2. Parse each log line (handles multiple formats)
3. Write to DuckDB for analytics queries
4. Generate embeddings and index in FAISS for semantic search

## Supported Log Formats

### Fluentd/Fluent Bit Format
```json
{
  "log": "ERROR Connection timeout\n",
  "stream": "stderr",
  "time": "2024-01-15T10:30:45.123456Z",
  "kubernetes": {
    "namespace_name": "production",
    "pod_name": "api-server-abc123",
    "container_name": "api",
    "host": "node-01",
    "labels": {"app": "api-service"}
  }
}
```

### Docker JSON Logs
```json
{
  "log": "2024-01-15 10:30:45 WARN Deprecated API\n",
  "stream": "stdout",
  "time": "2024-01-15T10:30:45.123Z"
}
```

### CRI Format (containerd/cri-o)
```json
{
  "log": "Request processed\n",
  "stream": "stdout",
  "time": "2024-01-15T10:30:45Z",
  "attrs": {
    "namespace": "staging",
    "pod": "worker-def456"
  }
}
```

### Generic JSON
```json
{
  "timestamp": "2024-01-15T10:30:45Z",
  "level": "error",
  "message": "Payment processing failed",
  "service": "payment-api"
}
```

### Plain Text
```
2024-01-15T10:30:45.123Z ERROR Failed to connect to database
```

## Architecture

```
File Created → S3 Event Simulator → Stream Processor
                                           ↓
                                    Log Normalizer
                                           ↓
                                   ┌───────┴───────┐
                                   ↓               ↓
                              DuckDB Store    FAISS Index
                              (Analytics)     (Semantic)
```

## Extending to Production

### AWS S3 + Kinesis

Replace `LocalS3EventSimulator` with Kinesis consumer:

```python
from amazon_kinesis import KinesisClient

async def kinesis_stream_events():
    client = KinesisClient(stream_name='k8s-logs')
    
    async for record in client.get_records():
        # record.data contains the log content
        yield S3Event(
            bucket=record.metadata['bucket'],
            key=record.metadata['key'],
            size=len(record.data),
            event_time=record.approximate_arrival_timestamp
        )
```

### Real S3 Events via SQS

```python
import aioboto3

async def sqs_stream_events():
    session = aioboto3.Session()
    
    async with session.client('sqs') as sqs:
        while True:
            response = await sqs.receive_message(
                QueueUrl='https://sqs.us-east-1.amazonaws.com/.../k8s-logs',
                MaxNumberOfMessages=10,
                WaitTimeSeconds=20
            )
            
            for message in response.get('Messages', []):
                event_data = json.loads(message['Body'])
                # Parse S3 event from SQS message
                for record in event_data['Records']:
                    yield S3Event(
                        bucket=record['s3']['bucket']['name'],
                        key=record['s3']['object']['key'],
                        size=record['s3']['object']['size'],
                        event_time=datetime.fromisoformat(record['eventTime'])
                    )
                
                # Delete message after processing
                await sqs.delete_message(
                    QueueUrl=...,
                    ReceiptHandle=message['ReceiptHandle']
                )
```

## Configuration

Adjust batch size and processing parameters in `.env`:

```bash
# Processing configuration
BATCH_SIZE=100              # Logs per batch
EMBEDDING_MODEL=all-MiniLM-L6-v2

# Storage paths
DUCKDB_PATH=./data/logs.duckdb
FAISS_INDEX_PATH=./data/embeddings.faiss
```

## Monitoring

The processor prints metrics periodically:

```
Processed batch: 100 logs → Analytics: 100, Vector: 100

=== Processing Metrics ===
Events received: 5
Logs parsed: 523
Logs failed: 2
Written to analytics: 523
Written to vector store: 523
Batches processed: 6
Success rate: 99.6%
```

## Error Handling

**Parse failures**: Logged but don't stop processing
**S3 fetch failures**: Retried with exponential backoff (3 attempts)
**Storage write failures**: Logged, batch continues
**Vector indexing failures**: Analytics writes succeed independently

## Testing

Run the test suite:

```bash
# Test log normalizer
pytest tests/test_normalizer.py -v

# Test with sample data
python -m src.ingestion.stream_processor ./data/sample_logs
```
