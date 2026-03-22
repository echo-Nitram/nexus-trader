"""
Nexus AI Trader 2026 - Claude Provider (Section 3.3.1)
Anthropic Claude Sonnet 4 - Primary AI provider.
Strengths: Superior logical reasoning, reliable JSON structured output.
"""

import json
import time
from datetime import datetime

import anthropic

from config import settings
from logger import get_logger
from modules.brain.providers.base import BaseLLMProvider, LLMResponse

log = get_logger("provider.claude")

# Claude Sonnet 4 pricing (per 1M tokens)
COST_INPUT_PER_1M = 3.00
COST_OUTPUT_PER_1M = 15.00
MODEL = "claude-sonnet-4-20250514"


class ClaudeProvider(BaseLLMProvider):
    """
    Anthropic Claude provider.
    Primary AI for technical analysis and trade decisions.
    """

    def __init__(self):
        super().__init__("claude")
        self.client: anthropic.AsyncAnthropic | None = None
        self.model = MODEL

    def _ensure_client(self):
        """Lazy-initialize the Anthropic client."""
        if self.client is None:
            if not settings.anthropic_api_key or settings.anthropic_api_key.startswith("your_"):
                raise ValueError("ANTHROPIC_API_KEY not configured in .env")
            self.client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Send prompt to Claude and get structured response."""
        self._ensure_client()

        start = time.perf_counter()

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=2048,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_prompt}
                ],
            )

            latency_ms = int((time.perf_counter() - start) * 1000)
            self._last_latency_ms = latency_ms

            raw_text = response.content[0].text
            tokens_in = response.usage.input_tokens
            tokens_out = response.usage.output_tokens

            # Calculate cost
            cost = (tokens_in / 1_000_000 * COST_INPUT_PER_1M) + \
                   (tokens_out / 1_000_000 * COST_OUTPUT_PER_1M)

            # Try to parse JSON from response
            parsed = self._extract_json(raw_text)

            self.is_available = True

            log.info(
                f"Claude response: {latency_ms}ms | "
                f"tokens: {tokens_in}+{tokens_out} | "
                f"cost: ${cost:.4f}"
            )

            return LLMResponse(
                raw_text=raw_text,
                parsed_json=parsed,
                model=self.model,
                provider="claude",
                latency_ms=latency_ms,
                tokens_input=tokens_in,
                tokens_output=tokens_out,
                cost_usd=cost,
                timestamp=datetime.utcnow(),
            )

        except anthropic.APIConnectionError as e:
            self.is_available = False
            log.error(f"Claude connection error: {e}")
            raise
        except anthropic.RateLimitError as e:
            log.warning(f"Claude rate limited: {e}")
            raise
        except anthropic.APIStatusError as e:
            self.is_available = False
            log.error(f"Claude API error {e.status_code}: {e.message}")
            raise

    async def health_check(self) -> bool:
        """Quick health check - send a minimal prompt."""
        try:
            self._ensure_client()
            start = time.perf_counter()

            response = await self.client.messages.create(
                model=self.model,
                max_tokens=10,
                messages=[{"role": "user", "content": "ping"}],
            )

            self._last_latency_ms = int((time.perf_counter() - start) * 1000)
            self.is_available = True
            log.info(f"Claude health check OK ({self._last_latency_ms}ms)")
            return True

        except Exception as e:
            self.is_available = False
            log.error(f"Claude health check failed: {e}")
            return False

    @staticmethod
    def _extract_json(text: str) -> dict | None:
        """Extract JSON from Claude's response (handles markdown code blocks)."""
        # Try direct parse first
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Try extracting from ```json ... ``` blocks
        if "```json" in text:
            try:
                start = text.index("```json") + 7
                end = text.index("```", start)
                return json.loads(text[start:end].strip())
            except (ValueError, json.JSONDecodeError):
                pass

        # Try extracting from ``` ... ``` blocks
        if "```" in text:
            try:
                start = text.index("```") + 3
                end = text.index("```", start)
                return json.loads(text[start:end].strip())
            except (ValueError, json.JSONDecodeError):
                pass

        # Try finding JSON object in text
        try:
            start = text.index("{")
            end = text.rindex("}") + 1
            return json.loads(text[start:end])
        except (ValueError, json.JSONDecodeError):
            pass

        return None
