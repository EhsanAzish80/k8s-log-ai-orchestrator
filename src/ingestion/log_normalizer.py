"""Log normalization for heterogeneous Kubernetes log formats.

Handles multiple log formats from different sources:
- Fluentd/Fluent Bit (structured JSON with kubernetes metadata)
- Docker JSON logs (docker inspect format)
- CRI logs (containerd/cri-o format)
- Plain application logs (best-effort parsing)

Normalizes all formats into a consistent internal schema for storage and search.
"""
import json
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, Any


class LogLevel(str, Enum):
    """Standard log levels."""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    FATAL = "FATAL"
    UNKNOWN = "UNKNOWN"


@dataclass
class NormalizedLog:
    """
    Canonical log schema used throughout the system.
    
    Design: All optional fields allow graceful degradation when source data is incomplete.
    Timestamp and message are required because they're needed for both SQL and vector search.
    """
    
    # Core fields (always present)
    timestamp: datetime
    message: str
    
    # Kubernetes metadata (may be absent for non-K8s logs)
    namespace: Optional[str] = None
    pod_name: Optional[str] = None
    container_name: Optional[str] = None
    node_name: Optional[str] = None
    
    # Application metadata
    service_name: Optional[str] = None
    level: LogLevel = LogLevel.UNKNOWN
    
    # Stream metadata
    stream: Optional[str] = None  # stdout/stderr
    
    # Original data for debugging
    source_format: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for database insertion."""
        data = asdict(self)
        # Convert datetime to ISO string for JSON serialization
        data['timestamp'] = self.timestamp.isoformat()
        data['level'] = self.level.value
        return data


class LogNormalizer:
    """
    Normalizes heterogeneous log formats into consistent schema.
    
    Design: Detection is order-dependent, checking most specific formats first.
    Each format handler is independent, making it easy to add new formats.
    """
    
    # Regex patterns for severity extraction from plain text
    SEVERITY_PATTERNS = [
        (re.compile(r'\b(FATAL|fatal)\b'), LogLevel.FATAL),
        (re.compile(r'\b(ERROR|error|err|ERR)\b'), LogLevel.ERROR),
        (re.compile(r'\b(WARN|warn|warning|WARNING)\b'), LogLevel.WARN),
        (re.compile(r'\b(INFO|info)\b'), LogLevel.INFO),
        (re.compile(r'\b(DEBUG|debug|trace|TRACE)\b'), LogLevel.DEBUG),
    ]
    
    def normalize(self, raw_log: str) -> Optional[NormalizedLog]:
        """
        Normalize a single log line to canonical schema.
        
        Returns None if log is unparseable or should be filtered out.
        """
        try:
            data = json.loads(raw_log)
        except json.JSONDecodeError:
            # Plain text log - treat entire line as message
            return self._normalize_plaintext(raw_log)
        
        # Try format-specific parsers in order of specificity
        if self._is_fluentd_format(data):
            return self._normalize_fluentd(data)
        elif self._is_docker_format(data):
            return self._normalize_docker(data)
        elif self._is_cri_format(data):
            return self._normalize_cri(data)
        else:
            # Fallback: treat as generic JSON log
            return self._normalize_generic_json(data)
    
    # Format detection methods
    
    def _is_fluentd_format(self, data: dict) -> bool:
        """Fluentd format has 'kubernetes' metadata object."""
        return 'kubernetes' in data and isinstance(data['kubernetes'], dict)
    
    def _is_docker_format(self, data: dict) -> bool:
        """Docker format has 'log' and 'stream' at top level."""
        return 'log' in data and 'stream' in data and 'attrs' not in data
    
    def _is_cri_format(self, data: dict) -> bool:
        """CRI format has specific structure with attrs."""
        return 'log' in data and 'stream' in data and 'attrs' in data
    
    # Format-specific normalization
    
    def _normalize_fluentd(self, data: dict) -> NormalizedLog:
        """
        Normalize Fluentd/Fluent Bit format.
        
        Example input:
        {
            "log": "Application started\\n",
            "stream": "stdout",
            "time": "2024-01-15T10:30:45.123456Z",
            "kubernetes": {
                "namespace_name": "production",
                "pod_name": "api-server-abc",
                "container_name": "api",
                "host": "node-01",
                "labels": {"app": "api"}
            }
        }
        """
        k8s = data['kubernetes']
        
        # Extract service name from labels or pod name
        service_name = self._extract_service_name(
            k8s.get('labels', {}),
            k8s.get('pod_name', '')
        )
        
        return NormalizedLog(
            timestamp=self._parse_timestamp(data.get('time')),
            message=data.get('log', '').rstrip('\n'),
            namespace=k8s.get('namespace_name'),
            pod_name=k8s.get('pod_name'),
            container_name=k8s.get('container_name'),
            node_name=k8s.get('host'),
            service_name=service_name,
            level=self._infer_level(data.get('log', '')),
            stream=data.get('stream'),
            source_format='fluentd',
            raw=data,
        )
    
    def _normalize_docker(self, data: dict) -> NormalizedLog:
        """
        Normalize Docker JSON log format.
        
        Example input:
        {
            "log": "2024-01-15 10:30:45 ERROR Connection failed\\n",
            "stream": "stderr",
            "time": "2024-01-15T10:30:45.123Z"
        }
        """
        return NormalizedLog(
            timestamp=self._parse_timestamp(data.get('time')),
            message=data.get('log', '').rstrip('\n'),
            level=self._infer_level(data.get('log', '')),
            stream=data.get('stream'),
            source_format='docker',
            raw=data,
        )
    
    def _normalize_cri(self, data: dict) -> NormalizedLog:
        """
        Normalize CRI (containerd/cri-o) format.
        
        Example input:
        {
            "log": "Connection established\\n",
            "stream": "stdout",
            "time": "2024-01-15T10:30:45.123Z",
            "attrs": {
                "namespace": "production",
                "pod": "worker-xyz"
            }
        }
        """
        attrs = data.get('attrs', {})
        
        return NormalizedLog(
            timestamp=self._parse_timestamp(data.get('time')),
            message=data.get('log', '').rstrip('\n'),
            namespace=attrs.get('namespace'),
            pod_name=attrs.get('pod'),
            container_name=attrs.get('container'),
            level=self._infer_level(data.get('log', '')),
            stream=data.get('stream'),
            source_format='cri',
            raw=data,
        )
    
    def _normalize_generic_json(self, data: dict) -> NormalizedLog:
        """
        Fallback for generic JSON logs.
        
        Attempts to extract common fields using heuristics.
        """
        # Try common timestamp field names
        timestamp = None
        for ts_field in ['timestamp', 'time', '@timestamp', 'datetime', 'ts']:
            if ts_field in data:
                timestamp = self._parse_timestamp(data[ts_field])
                break
        
        # Try common message field names
        message = None
        for msg_field in ['message', 'msg', 'log', 'text']:
            if msg_field in data:
                message = str(data[msg_field])
                break
        
        # Default to entire JSON if no message field found
        if not message:
            message = json.dumps(data)
        
        # Try common level field names
        level = LogLevel.UNKNOWN
        for level_field in ['level', 'severity', 'loglevel']:
            if level_field in data:
                level = self._parse_level_string(str(data[level_field]))
                break
        
        if level == LogLevel.UNKNOWN:
            level = self._infer_level(message)
        
        return NormalizedLog(
            timestamp=timestamp or datetime.utcnow(),
            message=message,
            level=level,
            service_name=data.get('service') or data.get('app'),
            source_format='generic_json',
            raw=data,
        )
    
    def _normalize_plaintext(self, text: str) -> NormalizedLog:
        """
        Handle plain text logs with no JSON structure.
        
        Best-effort extraction of timestamp and level from message.
        """
        # Try to extract ISO timestamp from beginning of line
        timestamp_match = re.match(
            r'^(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)',
            text
        )
        
        if timestamp_match:
            timestamp = self._parse_timestamp(timestamp_match.group(1))
            message = text[len(timestamp_match.group(0)):].lstrip()
        else:
            timestamp = datetime.utcnow()
            message = text
        
        return NormalizedLog(
            timestamp=timestamp,
            message=message.rstrip('\n'),
            level=self._infer_level(message),
            source_format='plaintext',
        )
    
    # Helper methods
    
    def _parse_timestamp(self, ts: Optional[Any]) -> datetime:
        """Parse various timestamp formats."""
        if not ts:
            return datetime.utcnow()
        
        if isinstance(ts, datetime):
            return ts
        
        ts_str = str(ts)
        
        # Try ISO format
        try:
            return datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
        except ValueError:
            pass
        
        # Try Unix timestamp (seconds or milliseconds)
        try:
            ts_float = float(ts_str)
            # If timestamp is in milliseconds
            if ts_float > 1e12:
                ts_float /= 1000
            return datetime.fromtimestamp(ts_float)
        except ValueError:
            pass
        
        # Fallback to current time
        return datetime.utcnow()
    
    def _infer_level(self, message: str) -> LogLevel:
        """Infer log level from message content using regex patterns."""
        for pattern, level in self.SEVERITY_PATTERNS:
            if pattern.search(message):
                return level
        return LogLevel.UNKNOWN
    
    def _parse_level_string(self, level_str: str) -> LogLevel:
        """Parse explicit level string."""
        level_upper = level_str.upper()
        try:
            return LogLevel(level_upper)
        except ValueError:
            # Handle common variations
            if 'ERR' in level_upper:
                return LogLevel.ERROR
            elif 'WARN' in level_upper:
                return LogLevel.WARN
            elif 'INF' in level_upper:
                return LogLevel.INFO
            elif 'DBG' in level_upper or 'TRACE' in level_upper:
                return LogLevel.DEBUG
            return LogLevel.UNKNOWN
    
    def _extract_service_name(self, labels: dict, pod_name: str) -> Optional[str]:
        """
        Extract service name from Kubernetes labels or pod name.
        
        Common label conventions:
        - app, app.kubernetes.io/name
        - service
        - component
        """
        for label_key in ['app', 'app.kubernetes.io/name', 'service', 'component']:
            if label_key in labels:
                return labels[label_key]
        
        # Extract from pod name (format: <service>-<deployment-hash>-<pod-id>)
        if pod_name:
            parts = pod_name.rsplit('-', 2)
            if len(parts) >= 2:
                return parts[0]
        
        return None


# Batch normalization for efficiency
class BatchNormalizer:
    """
    Process multiple log lines in a single call.
    
    Design: Enables parallel processing and better error handling.
    Failed logs are skipped rather than failing entire batch.
    """
    
    def __init__(self):
        self.normalizer = LogNormalizer()
    
    def normalize_batch(self, raw_logs: list[str]) -> list[NormalizedLog]:
        """
        Normalize multiple log lines, skipping unparseable entries.
        
        Returns list of successfully normalized logs.
        Failed logs are logged but don't block the batch.
        """
        results = []
        
        for i, raw_log in enumerate(raw_logs):
            try:
                normalized = self.normalizer.normalize(raw_log)
                if normalized:
                    results.append(normalized)
            except Exception as e:
                # Log parsing errors but continue processing
                print(f"Failed to normalize log at index {i}: {e}")
                continue
        
        return results
