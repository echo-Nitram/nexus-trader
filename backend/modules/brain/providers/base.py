"""
Nexus AI Trader 2026 - LLM Provider Base (Section 3.3.1)
Abstract interface that all AI providers must implement.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from logger import get_logger

log = get_logger("provider")


@dataclass
class LLMResponse:
    """Standardized response from any LLM provider."""

    raw_text: str
    parsed_json: dict | None
    model: str
    provider: str
    latency_ms: int
    tokens_input: int
    tokens_output: int
    cost_usd: float
    timestamp: datetime


class BaseLLMProvider(ABC):
    """
    Abstract base for all LLM providers.
    Each provider (Claude, Gemini, Ollama) implements this interface.
    """

    def __init__(self, name: str):
        self.name = name
        self.is_available = False
        self._last_latency_ms: int = 0

    @abstractmethod
    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Send a prompt and get a structured response."""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Verify the provider is reachable and responsive."""
        pass

    @property
    def latency_ms(self) -> int:
        return self._last_latency_ms

    def __repr__(self):
        return f"{self.__class__.__name__}(name={self.name}, available={self.is_available})"
