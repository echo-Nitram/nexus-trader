"""
Nexus AI Trader 2026 - System Event Models
Pydantic v2 schemas for all event types flowing through the Event Bus.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ============================================================
# Market Data Events (Section 3.2)
# ============================================================

class CandleData(BaseModel):
    """Single OHLCV candle."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


class Indicators(BaseModel):
    """Technical indicators computed from candle data."""

    rsi_14: Optional[float] = None
    macd_line: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_histogram: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_middle: Optional[float] = None
    bb_lower: Optional[float] = None
    atr_14: Optional[float] = None


class OrderbookLevel(BaseModel):
    """Single level of the orderbook."""

    price: float
    quantity: float


class MarketSnapshot(BaseModel):
    """
    Complete market snapshot sent to the Brain for analysis.
    Contains candles, indicators, orderbook, and sentiment.
    """

    symbol: str
    timeframe: str = "1h"
    candles: list[CandleData] = Field(default_factory=list)
    indicators: Indicators = Field(default_factory=Indicators)
    orderbook_bids: list[OrderbookLevel] = Field(default_factory=list)
    orderbook_asks: list[OrderbookLevel] = Field(default_factory=list)
    spread_pct: Optional[float] = None
    funding_rate: Optional[float] = None
    fear_greed_index: Optional[int] = None
    sentiment_summary: str = ""
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
# Risk Events (Section 3.4 / Table 4.2)
# ============================================================

class RiskEventType(str, Enum):
    REJECTION = "REJECTION"
    PAUSE = "PAUSE"
    DRAWDOWN_LIMIT = "DRAWDOWN_LIMIT"
    KILLSWITCH = "KILLSWITCH"
    INCOHERENCE = "INCOHERENCE"
    POSITION_REDUCED = "POSITION_REDUCED"


class RiskEvent(BaseModel):
    """Risk Guardian event when a rule is triggered."""

    event_type: RiskEventType
    rule_triggered: str = Field(description="L1-L11 rule code")
    details: dict = Field(default_factory=dict)
    balance_at_event: float = 0.0
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
# Order Events (Section 3.5)
# ============================================================

class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    ERROR = "ERROR"


class OrderResult(BaseModel):
    """Result from the Execution Engine after order submission."""

    symbol: str
    side: str  # BUY or SELL
    status: OrderStatus
    requested_price: float
    executed_price: Optional[float] = None
    quantity: float
    slippage_pct: Optional[float] = None
    fees_usd: Optional[float] = None
    exchange_order_id: Optional[str] = None
    error_message: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
# Portfolio State (Section 3.6)
# ============================================================

class PortfolioState(BaseModel):
    """Current portfolio status from Portfolio Tracker."""

    balance_usdt: float = 0.0
    unrealized_pnl: float = 0.0
    open_positions: int = 0
    daily_pnl_pct: float = 0.0
    weekly_pnl_pct: float = 0.0
    positions: list[dict] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
# Health Events (Section 3.8)
# ============================================================

class ModuleStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    DOWN = "down"
    UNKNOWN = "unknown"


class HealthStatus(BaseModel):
    """Health status of a single module."""

    module_name: str
    status: ModuleStatus
    last_heartbeat: Optional[datetime] = None
    uptime_seconds: float = 0.0
    error_message: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
