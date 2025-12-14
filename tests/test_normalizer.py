"""Test log normalization."""
import json
from datetime import datetime

import pytest

from src.ingestion.log_normalizer import (
    LogNormalizer,
    BatchNormalizer,
    NormalizedLog,
    LogLevel,
)


@pytest.fixture
def normalizer():
    """Create normalizer instance."""
    return LogNormalizer()


class TestFluentdFormat:
    """Test Fluentd/Fluent Bit log format parsing."""
    
    def test_complete_fluentd_log(self, normalizer):
        """Test parsing fully populated Fluentd log."""
        raw = json.dumps({
            "log": "ERROR Connection timeout to database\n",
            "stream": "stderr",
            "time": "2024-01-15T10:30:45.123456Z",
            "kubernetes": {
                "namespace_name": "production",
                "pod_name": "api-server-abc123",
                "container_name": "api",
                "host": "node-01",
                "labels": {"app": "api-service"}
            }
        })
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.namespace == "production"
        assert result.pod_name == "api-server-abc123"
        assert result.container_name == "api"
        assert result.node_name == "node-01"
        assert result.service_name == "api-service"
        assert result.level == LogLevel.ERROR
        assert result.stream == "stderr"
        assert "Connection timeout" in result.message
        assert result.source_format == "fluentd"
    
    def test_service_name_from_pod(self, normalizer):
        """Test service name extraction from pod name when labels absent."""
        raw = json.dumps({
            "log": "Starting up\n",
            "time": "2024-01-15T10:30:45Z",
            "kubernetes": {
                "pod_name": "nginx-deployment-abc-xyz",
                "namespace_name": "default"
            }
        })
        
        result = normalizer.normalize(raw)
        
        assert result.service_name == "nginx-deployment"


class TestDockerFormat:
    """Test Docker JSON log format."""
    
    def test_docker_log(self, normalizer):
        """Test standard Docker log format."""
        raw = json.dumps({
            "log": "2024-01-15 10:30:45 WARN Deprecated API used\n",
            "stream": "stdout",
            "time": "2024-01-15T10:30:45.123Z"
        })
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.level == LogLevel.WARN
        assert result.stream == "stdout"
        assert "Deprecated API" in result.message
        assert result.source_format == "docker"


class TestCRIFormat:
    """Test CRI (containerd/cri-o) format."""
    
    def test_cri_log_with_attrs(self, normalizer):
        """Test CRI log with attrs metadata."""
        raw = json.dumps({
            "log": "Request processed successfully\n",
            "stream": "stdout",
            "time": "2024-01-15T10:30:45Z",
            "attrs": {
                "namespace": "staging",
                "pod": "worker-def456",
                "container": "worker"
            }
        })
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.namespace == "staging"
        assert result.pod_name == "worker-def456"
        assert result.container_name == "worker"
        assert result.source_format == "cri"


class TestGenericJSON:
    """Test generic JSON log parsing."""
    
    def test_structured_json_log(self, normalizer):
        """Test generic structured JSON."""
        raw = json.dumps({
            "timestamp": "2024-01-15T10:30:45.123Z",
            "level": "error",
            "message": "Database connection failed",
            "service": "payment-api"
        })
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.level == LogLevel.ERROR
        assert result.message == "Database connection failed"
        assert result.service_name == "payment-api"
        assert result.source_format == "generic_json"
    
    def test_json_with_alternate_fields(self, normalizer):
        """Test JSON with alternate field names."""
        raw = json.dumps({
            "@timestamp": "2024-01-15T10:30:45Z",
            "msg": "Operation completed",
            "severity": "INFO"
        })
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.message == "Operation completed"
        assert result.level == LogLevel.INFO


class TestPlainText:
    """Test plain text log parsing."""
    
    def test_plaintext_with_timestamp(self, normalizer):
        """Test plain text with ISO timestamp."""
        raw = "2024-01-15T10:30:45.123Z ERROR Failed to connect"
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.level == LogLevel.ERROR
        assert "Failed to connect" in result.message
        assert result.source_format == "plaintext"
    
    def test_plaintext_no_timestamp(self, normalizer):
        """Test plain text without timestamp."""
        raw = "WARN This is a warning message"
        
        result = normalizer.normalize(raw)
        
        assert result is not None
        assert result.level == LogLevel.WARN
        assert "warning message" in result.message


class TestLogLevelInference:
    """Test log level detection."""
    
    @pytest.mark.parametrize("message,expected_level", [
        ("FATAL system crash", LogLevel.FATAL),
        ("ERROR connection failed", LogLevel.ERROR),
        ("WARN deprecated API", LogLevel.WARN),
        ("INFO starting service", LogLevel.INFO),
        ("DEBUG variable value = 42", LogLevel.DEBUG),
        ("just a normal message", LogLevel.UNKNOWN),
    ])
    def test_level_inference(self, normalizer, message, expected_level):
        """Test various log level patterns."""
        assert normalizer._infer_level(message) == expected_level


class TestBatchNormalizer:
    """Test batch processing."""
    
    def test_batch_processing(self):
        """Test normalizing multiple logs at once."""
        batch_normalizer = BatchNormalizer()
        
        raw_logs = [
            json.dumps({"log": "ERROR test 1", "time": "2024-01-15T10:30:45Z"}),
            json.dumps({"log": "INFO test 2", "time": "2024-01-15T10:30:46Z"}),
            "2024-01-15T10:30:47Z WARN test 3",
        ]
        
        results = batch_normalizer.normalize_batch(raw_logs)
        
        assert len(results) == 3
        assert results[0].level == LogLevel.ERROR
        assert results[1].level == LogLevel.INFO
        assert results[2].level == LogLevel.WARN
    
    def test_batch_with_failures(self):
        """Test batch processing with some invalid logs."""
        batch_normalizer = BatchNormalizer()
        
        raw_logs = [
            json.dumps({"log": "valid log", "time": "2024-01-15T10:30:45Z"}),
            "invalid json{{{",
            json.dumps({"log": "another valid log", "time": "2024-01-15T10:30:46Z"}),
        ]
        
        results = batch_normalizer.normalize_batch(raw_logs)
        
        # Should have 3 results - the invalid JSON becomes plaintext log
        assert len(results) == 3


class TestTimestampParsing:
    """Test timestamp format handling."""
    
    def test_iso_timestamp(self, normalizer):
        """Test ISO 8601 timestamp."""
        ts = normalizer._parse_timestamp("2024-01-15T10:30:45.123456Z")
        assert isinstance(ts, datetime)
        assert ts.year == 2024
    
    def test_unix_timestamp(self, normalizer):
        """Test Unix timestamp."""
        ts = normalizer._parse_timestamp("1705318245")
        assert isinstance(ts, datetime)
    
    def test_unix_timestamp_milliseconds(self, normalizer):
        """Test Unix timestamp in milliseconds."""
        ts = normalizer._parse_timestamp("1705318245123")
        assert isinstance(ts, datetime)
    
    def test_invalid_timestamp_fallback(self, normalizer):
        """Test fallback to current time for invalid timestamp."""
        ts = normalizer._parse_timestamp("invalid")
        assert isinstance(ts, datetime)
