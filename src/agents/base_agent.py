"""Base agent abstractions and LLM interface.

Provides foundation for all specialized agents with:
- LLM provider abstraction
- Common prompt engineering utilities
- Structured output parsing
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional, List, Dict, Any
import json
import os

from openai import AsyncOpenAI
from src.logging_config import get_logger


class LLMProvider(str, Enum):
    """Supported LLM providers."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    LOCAL = "local"


@dataclass
class LLMMessage:
    """Standard message format across all LLM providers."""
    role: str  # "system", "user", "assistant"
    content: str


@dataclass
class LLMResponse:
    """Standardized LLM response."""
    content: str
    model: str
    tokens_used: int
    finish_reason: str


class LLMInterface(ABC):
    """
    Abstract interface for LLM providers.
    
    Design: All agents interact with this interface, not specific providers.
    Allows swapping OpenAI for local models without changing agent code.
    """
    
    @abstractmethod
    async def complete(
        self,
        messages: List[LLMMessage],
        temperature: float = 0.7,
        max_tokens: int = 1000,
    ) -> LLMResponse:
        """Generate completion from messages."""
        pass
    
    @abstractmethod
    async def complete_json(
        self,
        messages: List[LLMMessage],
        temperature: float = 0.7,
    ) -> Dict[str, Any]:
        """
        Generate structured JSON response.
        
        Uses function calling or JSON mode depending on provider.
        Guarantees valid JSON output.
        """
        pass


class OpenAILLM(LLMInterface):
    """OpenAI implementation of LLM interface."""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gpt-4-turbo-preview",
        base_url: Optional[str] = None,
    ):
        """
        Initialize OpenAI client.
        
        Args:
            api_key: OpenAI API key (defaults to OPENAI_API_KEY env var)
            model: Model to use (gpt-4-turbo-preview, gpt-3.5-turbo, etc.)
            base_url: Custom base URL for OpenAI-compatible endpoints
        """
        self.model = model
        self.client = AsyncOpenAI(
            api_key=api_key or os.getenv("OPENAI_API_KEY"),
            base_url=base_url,
        )
    
    async def complete(
        self,
        messages: List[LLMMessage],
        temperature: float = 0.7,
        max_tokens: int = 1000,
    ) -> LLMResponse:
        """Generate text completion."""
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": msg.role, "content": msg.content} for msg in messages],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        
        choice = response.choices[0]
        
        return LLMResponse(
            content=choice.message.content or "",
            model=response.model,
            tokens_used=response.usage.total_tokens,
            finish_reason=choice.finish_reason,
        )
    
    async def complete_json(
        self,
        messages: List[LLMMessage],
        temperature: float = 0.7,
    ) -> Dict[str, Any]:
        """Generate structured JSON output using JSON mode."""
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": msg.role, "content": msg.content} for msg in messages],
            temperature=temperature,
            response_format={"type": "json_object"},
        )
        
        content = response.choices[0].message.content or "{}"
        return json.loads(content)


class BaseAgent(ABC):
    """
    Abstract base class for all agents.
    
    Design principles:
    1. Each agent has a clear, single responsibility
    2. Prompts are explicit and version-controlled (not hidden in libraries)
    3. All LLM calls are logged for debugging
    4. Structured outputs are validated before returning
    """
    
    def __init__(
        self,
        llm: LLMInterface,
        name: str,
        system_prompt: str,
    ):
        """
        Initialize agent.
        
        Args:
            llm: LLM interface for model calls
            name: Agent identifier for logging
            system_prompt: Core instructions defining agent behavior
        """
        self.llm = llm
        self.name = name
        self.system_prompt = system_prompt
        self._call_count = 0
        self.logger = get_logger(f"AGENT.{name}")
    
    async def _complete(
        self,
        user_message: str,
        temperature: float = 0.7,
        max_tokens: int = 1000,
    ) -> str:
        """
        Internal method for simple text completion.
        
        Logs all LLM interactions for debugging.
        """
        self._call_count += 1
        
        messages = [
            LLMMessage(role="system", content=self.system_prompt),
            LLMMessage(role="user", content=user_message),
        ]
        
        # Log for debugging (in production, use proper logging)
        self.logger.debug(
            f"LLM call #{self._call_count}",
            prompt_preview=user_message[:100]
        )
        
        response = await self.llm.complete(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        
        self.logger.debug(
            f"LLM response #{self._call_count}",
            tokens=response.tokens_used,
            preview=response.content[:100]
        )
        
        return response.content
    
    async def _complete_json(
        self,
        user_message: str,
        temperature: float = 0.7,
    ) -> Dict[str, Any]:
        """
        Internal method for structured JSON completion.
        
        Ensures system prompt requests JSON output.
        """
        self._call_count += 1
        
        # Augment system prompt to request JSON
        json_system_prompt = (
            f"{self.system_prompt}\n\n"
            "You must respond with valid JSON only. No markdown, no explanations."
        )
        
        messages = [
            LLMMessage(role="system", content=json_system_prompt),
            LLMMessage(role="user", content=user_message),
        ]
        
        self.logger.debug(
            f"LLM call #{self._call_count} (JSON mode)",
            prompt_preview=user_message[:100]
        )
        
        response = await self.llm.complete_json(
            messages=messages,
            temperature=temperature,
        )
        
        self.logger.debug(
            f"LLM JSON response #{self._call_count}",
            keys=list(response.keys())
        )
        
        return response
    
    @abstractmethod
    async def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main processing method - must be implemented by subclasses.
        
        Args:
            input_data: Agent-specific input parameters
            
        Returns:
            Structured result dictionary
        """
        pass
    
    def get_capabilities(self) -> Dict[str, Any]:
        """
        Return agent capabilities and metadata.
        
        Used by router for agent selection.
        """
        return {
            "name": self.name,
            "call_count": self._call_count,
        }


# Prompt engineering utilities

def format_log_context(logs: List[Dict], max_logs: int = 50) -> str:
    """
    Format logs for LLM consumption.
    
    Design: Limits context size to prevent token overflow.
    Includes timestamp, level, pod, and message - enough for pattern detection.
    """
    if not logs:
        return "No logs provided."
    
    # Take most recent logs
    recent_logs = logs[-max_logs:] if len(logs) > max_logs else logs
    
    formatted = []
    for log in recent_logs:
        timestamp = log.get('timestamp', 'unknown')
        level = log.get('level', 'UNKNOWN')
        pod = log.get('pod_name', 'unknown')
        message = log.get('message', '')
        
        formatted.append(f"[{timestamp}] {level} {pod}: {message}")
    
    return "\n".join(formatted)


def format_schema_for_sql(schema: Dict[str, List[str]]) -> str:
    """
    Format database schema for SQL generation prompts.
    
    Args:
        schema: Dict mapping table names to list of column names
        
    Example:
        {
            "logs": ["timestamp", "namespace", "pod_name", "level", "message"],
            "metrics": ["timestamp", "pod_name", "cpu_usage", "memory_usage"]
        }
    """
    formatted = []
    for table, columns in schema.items():
        formatted.append(f"Table: {table}")
        formatted.append(f"Columns: {', '.join(columns)}")
        formatted.append("")
    
    return "\n".join(formatted)


def validate_json_output(data: Dict, required_fields: List[str]) -> bool:
    """
    Validate structured JSON output has required fields.
    
    Raises ValueError if validation fails.
    """
    missing = [field for field in required_fields if field not in data]
    
    if missing:
        raise ValueError(f"Missing required fields in LLM output: {missing}")
    
    return True
