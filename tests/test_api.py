"""Test API endpoints."""
import pytest
from fastapi.testclient import TestClient

from src.api.main import app

client = TestClient(app)


def test_root_endpoint():
    """Test root endpoint returns service info."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "k8s-log-ai-orchestrator"
    assert data["status"] == "running"


def test_health_check():
    """Test health check endpoint."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_readiness_check():
    """Test readiness probe."""
    response = client.get("/health/ready")
    assert response.status_code == 200
    data = response.json()
    assert "ready" in data
    assert "checks" in data


def test_example_queries():
    """Test example queries endpoint."""
    response = client.get("/query/examples")
    assert response.status_code == 200
    data = response.json()
    assert "examples" in data
    assert len(data["examples"]) > 0


@pytest.mark.skip(reason="Query endpoint not yet implemented")
def test_query_endpoint():
    """Test query endpoint with sample request."""
    response = client.post(
        "/query/",
        json={"query": "Show me all pod crashes in the last hour"},
    )
    assert response.status_code == 200
