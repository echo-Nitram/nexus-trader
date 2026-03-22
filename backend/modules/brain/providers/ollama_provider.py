"""
Nexus AI Trader 2026 - Ollama Provider (Section 3.3.1)
Local fallback using Ollama / Mistral 7B.
Strengths: No network dependency, free, privacy.
Limitation: Can only emit HOLD or close positions (Section 3.3.6).
"""

import json
import time
from datetime import datetime

import httpx

from config import settings
from logger import get_logger
from modules.brain.providers.base import BaseLLMProvider, LLMResponse

log = get_logger("provider.ollama")

OLLAMA_URL = "http://localhost:11434"
MODEL = "mistral:7b"


class OllamaProvider(BaseLLMProvider):
    """
    Ollama local provider (Mistral 7B).
    Fallback when external APIs are down.
    RESTRICTED: Can only emit HOLD or close existing positions.
    """

    def __init__(self):
        super().__init__("ollama")
        self.model = MODEL
        self.base_url = OLLAMA_URL

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Send prompt to Ollama local model."""
        start = time.perf_counter()

        # Append safety constraint to system prompt
        safe_system = (
            system_prompt + "\n\n"
            "CRITICAL RESTRICTION: You are running as a LOCAL FALLBACK model. "
            "You can ONLY respond with action='HOLD' or action='SELL' (to close "
            "existing positions). You MUST NOT emit BUY signals. This is a safety "
            "measure because the primary AI providers are unavailable."
        )

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": safe_system},
                            {"role": "user", "content": user_prompt},
                        ],
                        "stream": False,
                        "options": {
                            "temperature": 0.2,
                            "num_predict": 1024,
                        },
                        "format": "json",
                    },
                )
                response.raise_for_status()

            data = response.json()
            raw_text = data.get("message", {}).get("content", "")

            latency_ms = int((time.perf_counter() - start) * 1000)
            self._last_latency_ms = latency_ms

            # Ollama reports token counts
            tokens_in = data.get("prompt_eval_count", 0)
            tokens_out = data.get("eval_count", 0)

            parsed = self._extract_json(raw_text)

            # Safety enforcement: reject BUY signals from fallback
            if parsed and parsed.get("action", "").upper() == "BUY":
                log.warning("Ollama attempted BUY signal - overriding to HOLD")
                parsed["action"] = "HOLD"
                parsed["reasoning"] = (
                    "FALLBACK OVERRIDE: Local model attempted BUY but "
                    "fallback mode only allows HOLD or SELL. " +
                    parsed.get("reasoning", "")
                )

            self.is_available = True

            log.info(
                f"Ollama response: {latency_ms}ms | "
                f"tokens: {tokens_in}+{tokens_out} | "
                f"cost: $0.00 (local)"
            )

            return LLMResponse(
                raw_text=raw_text,
                parsed_json=parsed,
                model=self.model,
                provider="ollama",
                latency_ms=latency_ms,
                tokens_input=tokens_in,
                tokens_output=tokens_out,
                cost_usd=0.0,
                timestamp=datetime.utcnow(),
            )

        except httpx.ConnectError:
            self.is_available = False
            log.error("Ollama not running. Start with: ollama serve")
            raise
        except Exception as e:
            self.is_available = False
            log.error(f"Ollama error: {e}")
            raise

    async def health_check(self) -> bool:
        """Check if Ollama is running locally."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()

            models = response.json().get("models", [])
            model_names = [m.get("name", "") for m in models]

            if any("mistral" in n for n in model_names):
                self.is_available = True
                log.info(f"Ollama health check OK. Models: {model_names}")
                return True
            else:
                self.is_available = False
                log.warning(f"Ollama running but Mistral not found. Available: {model_names}")
                return False

        except Exception as e:
            self.is_available = False
            log.debug(f"Ollama not available: {e}")
            return False

    @staticmethod
    def _extract_json(text: str) -> dict | None:
        """Extract JSON from Ollama response."""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        try:
            start = text.index("{")
            end = text.rindex("}") + 1
            return json.loads(text[start:end])
        except (ValueError, json.JSONDecodeError):
            pass

        return None
