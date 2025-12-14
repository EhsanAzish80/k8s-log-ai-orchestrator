"""Structured logging for the entire system.

Provides consistent, auditable logging across all components:
- Ingestion pipeline
- Storage layers
- AI agents
- API endpoints

Design: Structured logging with component prefixes for easy filtering.
"""
import logging
import sys
from datetime import datetime
from typing import Optional, Dict, Any
import json


class StructuredLogger:
    """
    Structured logger with component-based prefixes.
    
    Design: Console-friendly format for development, JSON-ready for production.
    """
    
    def __init__(self, component: str, level: int = logging.INFO):
        """
        Initialize logger for a component.
        
        Args:
            component: Component name (e.g., "INGESTION", "AGENT", "STORAGE")
            level: Logging level
        """
        self.component = component.upper()
        self.logger = logging.getLogger(f"k8s-log-ai.{component}")
        self.logger.setLevel(level)
        
        # Avoid duplicate handlers
        if not self.logger.handlers:
            handler = logging.StreamHandler(sys.stdout)
            handler.setLevel(level)
            
            # Human-readable format
            formatter = logging.Formatter(
                fmt='[%(component)s] %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
    
    def info(self, message: str, **kwargs):
        """Log info message with optional structured data."""
        self._log(logging.INFO, message, **kwargs)
    
    def error(self, message: str, **kwargs):
        """Log error message with optional structured data."""
        self._log(logging.ERROR, message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        """Log warning message with optional structured data."""
        self._log(logging.WARNING, message, **kwargs)
    
    def debug(self, message: str, **kwargs):
        """Log debug message with optional structured data."""
        self._log(logging.DEBUG, message, **kwargs)
    
    def _log(self, log_level: int, message: str, **kwargs):
        """Internal logging method with structured data."""
        # Add structured data if provided
        if kwargs:
            structured = self._format_structured(**kwargs)
            message = f"{message} | {structured}"
        
        self.logger.log(log_level, message, extra={'component': self.component})
    
    def _format_structured(self, **kwargs) -> str:
        """Format structured data as key=value pairs."""
        parts = []
        for key, value in kwargs.items():
            # Truncate long values
            if isinstance(value, str) and len(value) > 100:
                value = value[:97] + "..."
            elif isinstance(value, (list, dict)):
                value = json.dumps(value)
                if len(value) > 100:
                    value = value[:97] + "..."
            
            parts.append(f"{key}={value}")
        
        return " ".join(parts)


# Global loggers for each component
def get_logger(component: str) -> StructuredLogger:
    """Get or create logger for component."""
    return StructuredLogger(component)


# Convenience functions for timing operations
class TimedOperation:
    """Context manager for timing operations."""
    
    def __init__(self, logger: StructuredLogger, operation: str):
        self.logger = logger
        self.operation = operation
        self.start_time = None
    
    def __enter__(self):
        self.start_time = datetime.now()
        self.logger.info(f"Starting: {self.operation}")
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        duration_ms = (datetime.now() - self.start_time).total_seconds() * 1000
        
        if exc_type is None:
            self.logger.info(
                f"Completed: {self.operation}",
                duration_ms=f"{duration_ms:.1f}"
            )
        else:
            self.logger.error(
                f"Failed: {self.operation}",
                duration_ms=f"{duration_ms:.1f}",
                error=str(exc_val)
            )
        
        # Don't suppress exceptions
        return False
