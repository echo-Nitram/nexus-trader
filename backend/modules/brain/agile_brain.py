"""
Nexus AI Trader 2026 - Agile Brain (Section 3.3)
Core AI module that orchestrates:
1. Multi-agent parallel analysis (Technical, Sentiment, Macro)
2. RAG memory enrichment
3. Weighted consensus
4. Trade signal generation

The Brain subscribes to MarketSnapshot events and publishes TradeSignal events.
"""

import time
from datetime import datetime

from pydantic import ValidationError

from modules.base import BaseModule
from event_bus import EventBus, Event, EventChannel
from models.signals import TradeSignal, TradeAction, AgentVote, AgentType, ConsensusResult
from models.events import MarketSnapshot, PortfolioState
from modules.brain.factory import BrainFactory
from modules.brain.agents.agent_runner import (
    run_all_agents_parallel,
    compute_consensus,
    _default_hold,
)
from modules.brain.memory.rag_memory import RAGMemory
from config import settings
from logger import get_logger

log = get_logger("brain")

# RAG memory weight in consensus (Section 3.3.2)
RAG_WEIGHT = 0.20


class AgileBrain(BaseModule):
    """
    The Brain: orchestrates AI agents, RAG memory, and consensus.
    Subscribes to MARKET_SNAPSHOT events.
    Publishes TRADE_SIGNAL events.
    """

    def __init__(self, event_bus: EventBus):
        super().__init__("agile_brain", event_bus)
        self.factory = BrainFactory()
        self.rag = RAGMemory()
        self._portfolio: PortfolioState | None = None
        self._processing = False
        self._last_signal: TradeSignal | None = None
        self._signal_count = 0

        # Subscribe to events
        self.event_bus.subscribe(
            EventChannel.MARKET_SNAPSHOT, self._on_market_snapshot
        )
        self.event_bus.subscribe(
            EventChannel.PORTFOLIO_UPDATE, self._on_portfolio_update
        )

    async def _run(self):
        """Brain runs reactively - processes events from subscriptions."""
        log.info(
            f"Agile Brain started | Provider: {self.factory.active_provider_name}"
        )
        # The Brain is event-driven, so _run just keeps alive
        while self._running:
            import asyncio
            await asyncio.sleep(1)

    async def _on_market_snapshot(self, event: Event):
        """Process a new market snapshot - run full analysis pipeline."""
        if self._processing:
            log.debug("Brain busy, skipping snapshot")
            return

        if not settings.trading_enabled and not settings.paper_trading:
            log.debug("Trading disabled, skipping analysis")
            return

        self._processing = True
        start = time.perf_counter()

        try:
            snapshot: MarketSnapshot = event.data
            log.info(
                f"Analyzing {snapshot.symbol} ({snapshot.timeframe}) | "
                f"Provider: {self.factory.active_provider_name}"
            )

            # Step 1: RAG - search similar past trades
            rag_context = await self.rag.search_similar(snapshot)

            # Step 2: Run all agents in parallel
            provider = self.factory.active_provider
            votes = await run_all_agents_parallel(
                provider=provider,
                snapshot=snapshot,
                rag_context=rag_context,
                portfolio=self._portfolio,
            )

            # Step 3: Build RAG vote from memory
            rag_vote = self._build_rag_vote(rag_context)

            # Step 4: Compute consensus
            action, consensus_score, votes_dict = compute_consensus(
                votes, rag_vote
            )

            # Step 5: Build final signal
            elapsed_ms = int((time.perf_counter() - start) * 1000)

            signal = self._build_final_signal(
                action=action,
                consensus_score=consensus_score,
                votes=votes,
                votes_dict=votes_dict,
                snapshot=snapshot,
                provider_name=self.factory.active_provider_name,
            )

            self._last_signal = signal
            self._signal_count += 1

            # Step 6: Publish signal to Event Bus
            await self.event_bus.publish(Event(
                channel=EventChannel.TRADE_SIGNAL,
                data=signal,
                source="agile_brain",
            ))

            log.info(
                f"Signal: {signal.action.value} {signal.symbol} | "
                f"Confidence: {signal.confidence}% | "
                f"Consensus: {consensus_score:.3f} | "
                f"Time: {elapsed_ms}ms | "
                f"Provider: {signal.provider_used}"
            )

        except Exception as e:
            log.error(f"Brain analysis failed: {e}", exc_info=True)
            # Emit HOLD on failure
            signal = _default_hold(
                settings.default_symbol,
                self.factory.active_provider_name,
                f"Analysis pipeline error: {str(e)[:200]}",
            )
            await self.event_bus.publish(Event(
                channel=EventChannel.TRADE_SIGNAL,
                data=signal,
                source="agile_brain",
            ))
        finally:
            self._processing = False

    async def _on_portfolio_update(self, event: Event):
        """Update portfolio state for context in analysis."""
        self._portfolio = event.data

    def _build_rag_vote(self, rag_context: list[dict]) -> AgentVote | None:
        """Build a vote from RAG memory results."""
        if not rag_context:
            return None

        # Analyze past similar trades
        buy_pnl = []
        sell_pnl = []
        hold_count = 0

        for trade in rag_context:
            action = trade.get("action_taken", "HOLD")
            pnl = trade.get("result_pnl_pct", 0)
            if action == "BUY":
                buy_pnl.append(pnl)
            elif action == "SELL":
                sell_pnl.append(pnl)
            else:
                hold_count += 1

        # Determine RAG recommendation based on past outcomes
        if buy_pnl and (not sell_pnl or sum(buy_pnl) / len(buy_pnl) > sum(sell_pnl) / len(sell_pnl)):
            avg = sum(buy_pnl) / len(buy_pnl)
            if avg > 0:
                action = TradeAction.BUY
                confidence = min(70, 40 + avg * 10)
            else:
                action = TradeAction.HOLD
                confidence = 30
        elif sell_pnl:
            avg = sum(sell_pnl) / len(sell_pnl)
            if avg > 0:
                action = TradeAction.SELL
                confidence = min(70, 40 + avg * 10)
            else:
                action = TradeAction.HOLD
                confidence = 30
        else:
            action = TradeAction.HOLD
            confidence = 20

        reasoning = (
            f"RAG memory: {len(rag_context)} similar trades found. "
            f"BUY avg PnL: {sum(buy_pnl)/len(buy_pnl):.2f}% " if buy_pnl else ""
            f"SELL avg PnL: {sum(sell_pnl)/len(sell_pnl):.2f}% " if sell_pnl else ""
            f"Recommending {action.value} based on historical similarity patterns."
        )

        return AgentVote(
            agent_type=AgentType.RAG_MEMORY,
            action=action,
            confidence=confidence,
            reasoning=reasoning if len(reasoning) >= 10 else "RAG memory analysis - insufficient data for strong recommendation",
            weight=RAG_WEIGHT,
        )

    def _build_final_signal(
        self,
        action: TradeAction,
        consensus_score: float,
        votes: list[AgentVote],
        votes_dict: dict[str, str],
        snapshot: MarketSnapshot,
        provider_name: str,
    ) -> TradeSignal:
        """Build the final TradeSignal from consensus results."""
        current_price = snapshot.candles[-1].close if snapshot.candles else 0
        atr = snapshot.indicators.atr_14 or (current_price * 0.02)

        # Calculate entry, SL, TP based on action
        entry_price = None
        stop_loss = None
        take_profit = None
        position_size_pct = 0.5

        if action == TradeAction.BUY:
            entry_price = current_price
            stop_loss = current_price - (atr * 1.5)
            take_profit = current_price + (atr * 3.0)
            position_size_pct = min(1.0, consensus_score)
        elif action == TradeAction.SELL:
            entry_price = current_price
            stop_loss = current_price + (atr * 1.5)
            take_profit = current_price - (atr * 3.0)
            position_size_pct = min(1.0, consensus_score)

        # Aggregate reasoning from all agents
        reasonings = [
            f"{v.agent_type.value}: {v.action.value}({v.confidence}%) - {v.reasoning[:80]}"
            for v in votes
        ]
        full_reasoning = f"Consensus {action.value} (score={consensus_score:.3f}). " + " | ".join(reasonings)

        return TradeSignal(
            action=action,
            symbol=snapshot.symbol,
            confidence=consensus_score * 100,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            position_size_pct=position_size_pct,
            reasoning=full_reasoning[:500],
            timeframe=snapshot.timeframe,
            agent_votes=votes_dict,
            provider_used=provider_name,
        )

    async def switch_provider(self, provider_name: str) -> bool:
        """Switch AI provider (called from API/UI)."""
        return await self.factory.set_active_provider(provider_name)

    def get_status(self) -> dict:
        """Full Brain status for dashboard."""
        return {
            "factory": self.factory.get_status(),
            "rag": self.rag.get_stats(),
            "last_signal": {
                "action": self._last_signal.action.value,
                "confidence": self._last_signal.confidence,
                "timestamp": self._last_signal.timestamp.isoformat(),
            } if self._last_signal else None,
            "signal_count": self._signal_count,
            "processing": self._processing,
        }
