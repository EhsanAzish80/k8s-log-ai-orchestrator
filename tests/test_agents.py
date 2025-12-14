"""Test AI agents."""
import pytest

from src.agents.devops_agent import DevOpsAgent
from src.agents.analytics_agent import AnalyticsAgent


@pytest.mark.skip(reason="Agents not yet implemented")
class TestDevOpsAgent:
    """Test DevOps agent functionality."""

    def test_classify_search_query(self):
        """Test query classification for search intent."""
        # agent = DevOpsAgent(llm=None, vector_store=None, sql_store=None)
        # intent = agent._classify_intent("Show me pod crashes")
        # assert intent == "search"
        pass

    def test_classify_count_query(self):
        """Test query classification for aggregation intent."""
        pass


@pytest.mark.skip(reason="Agents not yet implemented")
class TestAnalyticsAgent:
    """Test Analytics agent functionality."""

    def test_generate_aggregation_sql(self):
        """Test SQL generation for analytics queries."""
        pass

    def test_timeseries_formatting(self):
        """Test time-series result formatting."""
        pass
