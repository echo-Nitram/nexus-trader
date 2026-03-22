"""
Nexus AI Trader 2026 - Prompt Builder (Section 3.3.4)
Renders Jinja2 templates for each agent with market data context.
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from config import PROMPTS_DIR
from models.events import MarketSnapshot, PortfolioState
from logger import get_logger

log = get_logger("brain.prompts")

# Initialize Jinja2 environment
_env = Environment(
    loader=FileSystemLoader(str(PROMPTS_DIR)),
    trim_blocks=True,
    lstrip_blocks=True,
)


def build_system_prompt(agent_type: str, symbol: str, timeframe: str) -> str:
    """Build the system prompt for a specific agent type."""
    template = _env.get_template("agent_system.j2")
    return template.render(
        agent_type=agent_type,
        symbol=symbol,
        timeframe=timeframe,
    )


def build_market_prompt(
    snapshot: MarketSnapshot,
    rag_context: list[dict] | None = None,
    portfolio: PortfolioState | None = None,
) -> str:
    """Build the user prompt with market data for analysis."""
    template = _env.get_template("market_analysis.j2")

    current_price = snapshot.candles[-1].close if snapshot.candles else 0
    price_change_24h = 0.0
    if len(snapshot.candles) >= 24:
        old_price = snapshot.candles[-24].close
        if old_price > 0:
            price_change_24h = ((current_price - old_price) / old_price) * 100

    return template.render(
        symbol=snapshot.symbol,
        timeframe=snapshot.timeframe,
        candles=snapshot.candles,
        current_price=f"{current_price:.2f}",
        price_change_24h=f"{price_change_24h:.2f}",
        indicators=snapshot.indicators,
        orderbook_bids=snapshot.orderbook_bids,
        orderbook_asks=snapshot.orderbook_asks,
        spread_pct=snapshot.spread_pct,
        fear_greed_index=snapshot.fear_greed_index,
        sentiment_summary=snapshot.sentiment_summary,
        funding_rate=snapshot.funding_rate,
        rag_context=rag_context or [],
        portfolio=portfolio,
    )
