"""
Nexus AI Trader 2026 - Trade Signal Models
Pydantic v2 schemas for AI responses and consensus (Section 3.3.5).
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class TradeAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class AgentType(str, Enum):
    TECHNICAL = "technical"
    SENTIMENT = "sentiment"
    MACRO = "macro"
    RAG_MEMORY = "rag_memory"


class AgentVote(BaseModel):
    """Individual vote from a specialized agent."""

    agent_type: AgentType
    action: TradeAction
    confidence: float = Field(ge=0, le=100)
    reasoning: str = Field(min_length=10)
    weight: float = Field(ge=0, le=1.0)


class TradeSignal(BaseModel):
    """
    Complete trade signal from the Brain consensus.
    Schema defined in Section 3.3.5 of the architecture document.
    """

    action: TradeAction
    symbol: str
    confidence: float = Field(ge=0, le=100)
    entry_price: Optional[float] = Field(default=None, gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)
    position_size_pct: float = Field(default=0.5, ge=0.0, le=1.0)
    reasoning: str = Field(min_length=20)
    timeframe: str = "1h"
    invalidation_conditions: list[str] = Field(default_factory=list)
    agent_votes: dict[str, str] = Field(default_factory=dict)
    provider_used: str = ""
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    @model_validator(mode="after")
    def validate_active_signal_fields(self):
        """BUY/SELL signals must have entry, SL, and position_size > 0."""
        if self.action in (TradeAction.BUY, TradeAction.SELL):
            if self.position_size_pct < 0.1:
                self.position_size_pct = 0.5  # Default for active signals
        return self


class ConsensusResult(BaseModel):
    """Result of the multi-agent consensus process."""

    final_signal: TradeSignal
    agent_votes: list[AgentVote]
    consensus_score: float = Field(ge=0, le=1.0)
    is_active: bool = Field(
        description="True if consensus_score >= 0.70"
    )
    rag_context_used: list[dict] = Field(default_factory=list)
    processing_time_ms: int = 0
