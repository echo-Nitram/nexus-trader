"""
Nexus AI Trader 2026 - Brain Factory (Section 3.3.1)
Factory pattern for dynamic AI provider switching.
User can change the AI engine at runtime from the UI without stopping trading.
Implements fallback chain: Active Provider -> Other External -> Ollama Local.
"""

import asyncio
from datetime import datetime

from logger import get_logger
from modules.brain.providers.base import BaseLLMProvider, LLMResponse
from modules.brain.providers.claude_provider import ClaudeProvider
from modules.brain.providers.gemini_provider import GeminiProvider
from modules.brain.providers.ollama_provider import OllamaProvider

log = get_logger("brain.factory")

# Timeout for primary provider before trying fallback
PRIMARY_TIMEOUT_S = 10
RETRY_TIMEOUT_S = 15


class BrainFactory:
    """
    Factory that manages AI providers and implements the fallback chain.

    Fallback logic (Section 3.3.6):
    1. Active provider fails (10s timeout) -> retry with 15s timeout
    2. 2 retries fail -> try other external provider (Claude <-> Gemini)
    3. Both external fail -> Ollama local (HOLD/SELL only)
    """

    def __init__(self):
        self._providers: dict[str, BaseLLMProvider] = {
            "claude": ClaudeProvider(),
            "gemini": GeminiProvider(),
            "ollama": OllamaProvider(),
        }
        self._active_provider: str = "claude"
        self._fallback_active: bool = False
        self._last_switch: datetime | None = None

    @property
    def active_provider(self) -> BaseLLMProvider:
        return self._providers[self._active_provider]

    @property
    def active_provider_name(self) -> str:
        return self._active_provider

    @property
    def is_fallback(self) -> bool:
        return self._fallback_active

    def get_provider(self, name: str) -> BaseLLMProvider | None:
        return self._providers.get(name)

    async def set_active_provider(self, name: str) -> bool:
        """
        Switch the active AI provider (called from UI).
        Verifies connection before activating.
        Returns True if switch succeeded.
        """
        if name not in self._providers:
            log.error(f"Unknown provider: {name}")
            return False

        if name == self._active_provider:
            log.info(f"Provider already active: {name}")
            return True

        provider = self._providers[name]
        log.info(f"Switching provider: {self._active_provider} -> {name}...")

        # Health check before switching
        is_healthy = await provider.health_check()
        if not is_healthy:
            log.error(f"Provider {name} health check failed. Keeping {self._active_provider}")
            return False

        old = self._active_provider
        self._active_provider = name
        self._fallback_active = (name == "ollama")
        self._last_switch = datetime.utcnow()

        log.info(
            f"Provider switched: {old} -> {name} "
            f"(latency: {provider.latency_ms}ms)"
        )
        return True

    async def generate_with_fallback(
        self, system_prompt: str, user_prompt: str
    ) -> LLMResponse:
        """
        Generate response with full fallback chain.
        Tries: active -> retry -> other external -> ollama.
        """
        # --- Attempt 1: Active provider ---
        try:
            response = await asyncio.wait_for(
                self.active_provider.generate(system_prompt, user_prompt),
                timeout=PRIMARY_TIMEOUT_S,
            )
            self._fallback_active = False
            return response
        except Exception as e:
            log.warning(f"Provider {self._active_provider} failed (attempt 1): {e}")

        # --- Attempt 2: Retry with longer timeout ---
        try:
            response = await asyncio.wait_for(
                self.active_provider.generate(system_prompt, user_prompt),
                timeout=RETRY_TIMEOUT_S,
            )
            self._fallback_active = False
            return response
        except Exception as e:
            log.warning(f"Provider {self._active_provider} failed (attempt 2): {e}")

        # --- Attempt 3: Try other external provider ---
        other_external = "gemini" if self._active_provider == "claude" else "claude"
        other = self._providers[other_external]

        try:
            log.info(f"Trying fallback to {other_external}...")
            response = await asyncio.wait_for(
                other.generate(system_prompt, user_prompt),
                timeout=RETRY_TIMEOUT_S,
            )
            self._fallback_active = False
            log.warning(f"Using fallback provider: {other_external}")
            return response
        except Exception as e:
            log.warning(f"Fallback provider {other_external} also failed: {e}")

        # --- Attempt 4: Ollama local (HOLD/SELL only) ---
        ollama = self._providers["ollama"]
        try:
            log.warning("All external providers failed. Using Ollama local fallback.")
            self._fallback_active = True
            response = await asyncio.wait_for(
                ollama.generate(system_prompt, user_prompt),
                timeout=30,
            )
            return response
        except Exception as e:
            log.critical(f"ALL providers failed including Ollama: {e}")
            raise RuntimeError(
                "All AI providers are unavailable. Trading should be paused."
            )

    async def check_all_providers(self) -> dict[str, bool]:
        """Health check all providers. Used for status dashboard."""
        results = {}
        for name, provider in self._providers.items():
            try:
                results[name] = await provider.health_check()
            except Exception:
                results[name] = False
        return results

    def get_status(self) -> dict:
        """Full status for API/dashboard."""
        return {
            "active_provider": self._active_provider,
            "is_fallback": self._fallback_active,
            "last_switch": self._last_switch.isoformat() if self._last_switch else None,
            "providers": {
                name: {
                    "available": p.is_available,
                    "latency_ms": p.latency_ms,
                }
                for name, p in self._providers.items()
            },
        }
