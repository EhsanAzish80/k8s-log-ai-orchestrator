"""Parser for Kubernetes JSON logs.

Handles structured K8s log formats from various sources:
- kubectl logs output (JSON)
- Fluentd/Fluent Bit forwarded logs
- CRI container logs
"""
import json
from datetime import datetime
from typing import Dict, List, Optional


class K8sLogParser:
    """Parse and normalize Kubernetes logs from various sources."""

    def parse_log_file(self, content: bytes) -> List[Dict]:
        """
        Parse log file containing newline-delimited JSON.

        Expected format:
        {"log": "...", "stream": "stdout", "time": "2023-01-01T00:00:00Z", ...}
        """
        logs = []
        for line in content.decode("utf-8").splitlines():
            if not line.strip():
                continue

            try:
                log_entry = self._parse_line(line)
                if log_entry:
                    logs.append(log_entry)
            except Exception as e:
                print(f"Failed to parse log line: {e}")
                continue

        return logs

    def _parse_line(self, line: str) -> Optional[Dict]:
        """Parse a single log line."""
        data = json.loads(line)

        # Extract standard fields
        return {
            "timestamp": self._parse_timestamp(data.get("time")),
            "message": data.get("log", "").strip(),
            "stream": data.get("stream", "stdout"),
            "namespace": data.get("kubernetes", {}).get("namespace_name"),
            "pod": data.get("kubernetes", {}).get("pod_name"),
            "container": data.get("kubernetes", {}).get("container_name"),
            "node": data.get("kubernetes", {}).get("host"),
            "level": self._infer_log_level(data.get("log", "")),
            "raw": data,
        }

    def _parse_timestamp(self, ts_str: Optional[str]) -> datetime:
        """Parse ISO8601 timestamp."""
        if not ts_str:
            return datetime.utcnow()
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))

    def _infer_log_level(self, message: str) -> str:
        """Infer log level from message content."""
        msg_lower = message.lower()

        if any(kw in msg_lower for kw in ["error", "err", "exception", "fatal"]):
            return "ERROR"
        elif any(kw in msg_lower for kw in ["warn", "warning"]):
            return "WARN"
        elif any(kw in msg_lower for kw in ["info"]):
            return "INFO"
        elif any(kw in msg_lower for kw in ["debug", "trace"]):
            return "DEBUG"
        else:
            return "INFO"  # Default
