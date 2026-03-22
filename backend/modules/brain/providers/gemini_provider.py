"""
Nexus AI Trader 2026 - Gemini Provider (Section 3.3.1)
Google Gemini 2.5 Pro - Alternative AI provider.
Strengths: Massive context (1M tokens), low latency.
"""

import json
import time
from datetime import datetime

from google import genai
from google.genai import types

from config import settings
from logger import get_logger
from modules.brain.providers.base import BaseLLMProvider, LLMResponse

log = get_logger("provider.gemini")

# Gemini 2.5 Pro pricing (per 1M tokens)
COST_INPUT_PER_1M = 1.25
COST_OUTPUT_PER_1M = 10.00
MODEL = "gemini-2.5-pro-preview-05-06"


class GeminiProvider(BaseLLMProvider):
    """
    Google Gemini provider.
    Alternative AI for sentiment analysis and large context processing.
    """

    def __init__(self):
        super().__init__("gemini")
        self.client: genai.Client | None = None
        self.model = MODEL

    def _ensure_client(self):
        """Lazy-initialize the Gemini client."""
        if self.client is None:
            if not settings.google_api_key or settings.google_api_key.startswith("your_"):
                raise ValueError("GOOGLE_API_KEY not configured in .env")
            self.client = genai.Client(api_key=settings.google_api_key)

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Send prompt to Gemini and get structured response."""
        self._ensure_client()

        start = time.perf_counter()

        try:
            response = await self.client.aio.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    max_output_tokens=2048,
                    temperature=0.3,
                    response_mime_type="application/json",
                ),
            )

            latency_ms = int((time.perf_counter() - start) * 1000)
            self._last_latency_ms = latency_ms

            raw_text = response.text or ""

            # Estimate tokens (Gemini doesn't always return exact counts)
            tokens_in = getattr(response.usage_metadata, "prompt_token_count", 0) or 0
            tokens_out = getattr(response.usage_metadata, "candidates_token_count", 0) or 0

            # Calculate cost
            cost = (tokens_in / 1_000_000 * COST_INPUT_PER_1M) + \
                   (tokens_out / 1_000_000 * COST_OUTPUT_PER_1M)

            parsed = self._extract_json(raw_text)

            self.is_available = True

            log.info(
                f"Gemini response: {latency_ms}ms | "
                f"tokens: {tokens_in}+{tokens_out} | "
                f"cost: ${cost:.4f}"
            )

            return LLMResponse(
                raw_text=raw_text,
                parsed_json=parsed,
                model=self.model,
                provider="gemini",
                latency_ms=latency_ms,
                tokens_input=tokens_in,
                tokens_output=tokens_out,
                cost_usd=cost,
                timestamp=datetime.utcnow(),
            )

        except Exception as e:
            self.is_available = False
            log.error(f"Gemini error: {e}")
            raise

    async def health_check(self) -> bool:
        """Quick health check."""
        try:
            self._ensure_client()
            start = time.perf_counter()

            response = await self.client.aio.models.generate_content(
                model=self.model,
                contents="respond with only: pong",
                config=types.GenerateContentConfig(max_output_tokens=10),
            )

            self._last_latency_ms = int((time.perf_counter() - start) * 1000)
            self.is_available = True
            log.info(f"Gemini health check OK ({self._last_latency_ms}ms)")
            return True

        except Exception as e:
            self.is_available = False
            log.error(f"Gemini health check failed: {e}")
            return False

    @staticmethod
    def _extract_json(text: str) -> dict | None:
        """Extract JSON from Gemini response."""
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
