# Example Queries

This document contains example queries the system can answer once logs are ingested.

## DevOps Troubleshooting

### Error Investigation
```
Query: "Show me all connection timeout errors in the last 2 hours"
Agent: DevOps
Method: Semantic search (FAISS) + time filter (SQL)
```

```
Query: "Which pods are in CrashLoopBackOff state?"
Agent: DevOps
Method: Semantic search for crash indicators
```

```
Query: "List all OOMKilled events in production namespace"
Agent: DevOps
Method: Keyword search + namespace filter
```

### Pod Health
```
Query: "Which pods restarted more than 3 times today?"
Agent: Analytics (aggregation)
Method: SQL COUNT GROUP BY pod with time filter
```

```
Query: "Show me warning logs from the ingress controller"
Agent: DevOps
Method: Component filter + log level filter
```

## Analytics and Trends

### Error Rates
```
Query: "What percentage of requests failed in the last hour?"
Agent: Analytics
Method: SQL aggregation (COUNT errors / COUNT total)
```

```
Query: "Show error rate by namespace over the last 24 hours"
Agent: Analytics
Method: SQL GROUP BY namespace, time bucket
```

### Resource Issues
```
Query: "How many pods had memory issues yesterday?"
Agent: Analytics
Method: Semantic search for OOM + date filter + count
```

```
Query: "Compare pod restart counts between staging and production"
Agent: Analytics
Method: SQL aggregation with namespace comparison
```

### Time-Series Analysis
```
Query: "Show hourly error counts for the api-server pod"
Agent: Analytics
Method: SQL GROUP BY time_bucket(1 hour), pod filter
```

## Hybrid Queries (Semantic + SQL)

```
Query: "Summarize database connection errors from the last 6 hours"
Agent: DevOps
Steps:
  1. Semantic search for "database connection error"
  2. Filter results by timestamp (last 6 hours)
  3. LLM summarization of top results
```

```
Query: "What are the top 5 most common errors in production?"
Agent: Analytics
Steps:
  1. Semantic clustering of error messages
  2. SQL GROUP BY error pattern
  3. ORDER BY count DESC LIMIT 5
```

## Natural Language Flexibility

The system should handle variations:
- "Show crashes" → "Show me all pod crashes"
- "Errors last hour" → "Show me errors from the last hour"
- "nginx problems" → "Show me issues with nginx pods"
- "Compare prod vs staging" → "Compare production and staging namespaces"

## Query Response Format

```json
{
  "query": "Show me all OOMKilled errors in the last hour",
  "results": [
    {
      "timestamp": "2024-01-15T10:30:48Z",
      "namespace": "staging",
      "pod": "worker-def456",
      "message": "OOMKilled: container exceeded memory limit",
      "level": "ERROR"
    }
  ],
  "sql_executed": "SELECT * FROM logs WHERE message LIKE '%OOMKilled%' AND timestamp > NOW() - INTERVAL 1 HOUR",
  "execution_time_ms": 45.3,
  "result_count": 1
}
```
