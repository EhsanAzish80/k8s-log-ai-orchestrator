"""Test log ingestion pipeline."""
import json

import pytest

from src.ingestion.log_parser import K8sLogParser


@pytest.fixture
def sample_k8s_log():
    """Sample Kubernetes log entry."""
    return json.dumps(
        {
            "log": "2024-01-15 10:30:45 ERROR Connection timeout to database\n",
            "stream": "stderr",
            "time": "2024-01-15T10:30:45.123456Z",
            "kubernetes": {
                "namespace_name": "production",
                "pod_name": "api-server-xyz",
                "container_name": "api",
                "host": "node-01",
            },
        }
    )


def test_parse_log_line(sample_k8s_log):
    """Test parsing a single log line."""
    parser = K8sLogParser()
    result = parser._parse_line(sample_k8s_log)

    assert result is not None
    assert result["namespace"] == "production"
    assert result["pod"] == "api-server-xyz"
    assert result["container"] == "api"
    assert result["node"] == "node-01"
    assert result["stream"] == "stderr"
    assert "Connection timeout" in result["message"]


def test_log_level_inference():
    """Test log level inference from message content."""
    parser = K8sLogParser()

    assert parser._infer_log_level("ERROR: something failed") == "ERROR"
    assert parser._infer_log_level("WARN: deprecated API") == "WARN"
    assert parser._infer_log_level("INFO: started successfully") == "INFO"
    assert parser._infer_log_level("DEBUG: variable value = 42") == "DEBUG"


def test_parse_log_file(sample_k8s_log):
    """Test parsing multi-line log file."""
    parser = K8sLogParser()
    content = (sample_k8s_log + "\n" + sample_k8s_log).encode("utf-8")

    logs = parser.parse_log_file(content)

    assert len(logs) == 2
    assert all(log["namespace"] == "production" for log in logs)
