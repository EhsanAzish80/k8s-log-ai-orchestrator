"""DuckDB storage for structured log queries.

DuckDB provides OLAP-style analytics on log data:
- Time-series aggregations
- Multi-dimensional grouping (namespace, pod, node, etc.)
- Full-text search
- Join with metadata
"""
import duckdb
import os
from typing import Any, Dict, List

from src.config import settings
from src.logging_config import get_logger


class DuckDBStore:
    """Manages DuckDB database for structured log storage."""

    def __init__(self, db_path: str = None):
        """Initialize DuckDB connection."""
        self.db_path = db_path or settings.duckdb_path
        self.logger = get_logger("STORAGE.DUCKDB")
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        self.conn = duckdb.connect(self.db_path)
        self._initialize_schema()
        
        self.logger.info(f"Initialized DuckDB", db_path=self.db_path)

    def _initialize_schema(self):
        """Create tables if they don't exist."""
        self.conn.execute("""
            CREATE SEQUENCE IF NOT EXISTS logs_id_seq START 1;
        """)
        
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY DEFAULT nextval('logs_id_seq'),
                timestamp TIMESTAMP NOT NULL,
                namespace VARCHAR,
                pod VARCHAR,
                container VARCHAR,
                node VARCHAR,
                level VARCHAR,
                message TEXT,
                stream VARCHAR,
                raw JSON,
                embedding_id INTEGER
            )
        """)

        # Create indexes for common query patterns
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_timestamp ON logs(timestamp DESC)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_namespace_pod ON logs(namespace, pod)"
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_level ON logs(level)")

    def insert_logs(self, logs: List[Dict[str, Any]]) -> int:
        """
        Insert batch of parsed logs.

        Returns number of rows inserted.
        """
        if not logs:
            return 0

        # Convert logs to rows
        rows = [
            (
                log.get("timestamp"),
                log.get("namespace"),
                log.get("pod"),
                log.get("container"),
                log.get("node"),
                log.get("level"),
                log.get("message"),
                log.get("stream"),
                log.get("raw"),
                log.get("embedding_id"),
            )
            for log in logs
        ]

        self.conn.executemany(
            """
            INSERT INTO logs (timestamp, namespace, pod, container, node, level, message, stream, raw, embedding_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            rows,
        )

        self.logger.debug(f"Inserted {len(rows)} logs")
        return len(rows)

    def query(self, sql: str) -> List[Dict[str, Any]]:
        """
        Execute SQL query and return results as list of dicts.
        
        Args:
            sql: SQL query string
            
        Returns:
            List of row dictionaries
        """
        result = self.conn.execute(sql).fetchall()
        columns = [desc[0] for desc in self.conn.description]
        return [dict(zip(columns, row)) for row in result]

    def close(self):
        """Close database connection."""
        self.conn.close()
