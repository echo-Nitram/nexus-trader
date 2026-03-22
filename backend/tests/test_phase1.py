"""
Nexus AI Trader 2026 - Phase 1 Verification Tests
Run with: pytest tests/test_phase1.py -v
"""

import asyncio
import sys
from pathlib import Path

import pytest

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestConfig:
    """Test configuration loading."""

    def test_settings_load(self):
        from config import settings
        assert settings.binance_testnet is True
        assert settings.max_risk_per_trade == 0.01
        assert settings.max_daily_drawdown == 0.03
        assert settings.max_open_positions == 2

    def test_directories(self):
        from config import ensure_directories, DATA_DIR
        ensure_directories()
        assert DATA_DIR.exists()


class TestDatabase:
    """Test database initialization."""

    def test_migrations_run(self, tmp_path, monkeypatch):
        import config
        monkeypatch.setattr(config, "DATA_DIR", tmp_path)

        import database
        monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")

        database.run_migrations()

        conn = database.get_connection()
        # Verify trades table exists
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='trades'"
        )
        assert cursor.fetchone() is not None

        # Verify all 4 tables
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = {row[0] for row in cursor.fetchall()}
        assert "trades" in tables
        assert "risk_events" in tables
        assert "ai_reasoning_log" in tables
        assert "portfolio_snapshots" in tables
        assert "schema_version" in tables
        conn.close()


class TestModels:
    """Test Pydantic model validation."""

    def test_trade_signal_valid(self):
        from models.signals import TradeSignal, TradeAction

        signal = TradeSignal(
            action=TradeAction.BUY,
            symbol="BTC/USDT",
            confidence=85,
            entry_price=65000.0,
            stop_loss=64000.0,
            take_profit=67000.0,
            position_size_pct=0.5,
            reasoning="Strong bullish momentum with RSI divergence and increasing volume across multiple timeframes",
            timeframe="1h",
            provider_used="claude",
        )
        assert signal.action == TradeAction.BUY
        assert signal.confidence == 85

    def test_trade_signal_hold(self):
        from models.signals import TradeSignal, TradeAction

        signal = TradeSignal(
            action=TradeAction.HOLD,
            symbol="BTC/USDT",
            confidence=40,
            reasoning="Insufficient consensus among agents, mixed signals from technical and sentiment analysis",
            provider_used="claude",
        )
        assert signal.action == TradeAction.HOLD

    def test_trade_signal_invalid_confidence(self):
        from models.signals import TradeSignal, TradeAction
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            TradeSignal(
                action=TradeAction.BUY,
                symbol="BTC/USDT",
                confidence=150,  # Invalid: > 100
                reasoning="x" * 50,
                provider_used="claude",
            )

    def test_trade_signal_short_reasoning(self):
        from models.signals import TradeSignal, TradeAction
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            TradeSignal(
                action=TradeAction.BUY,
                symbol="BTC/USDT",
                confidence=80,
                reasoning="Too short",  # Invalid: < 50 chars
                provider_used="claude",
            )


class TestEventBus:
    """Test Event Bus publish/subscribe."""

    @pytest.mark.asyncio
    async def test_publish_subscribe(self):
        from event_bus import EventBus, Event, EventChannel

        bus = EventBus()
        received = []

        async def handler(event: Event):
            received.append(event.data)

        bus.subscribe(EventChannel.MARKET_SNAPSHOT, handler)

        # Start bus in background
        task = asyncio.create_task(bus.start())

        # Publish event
        await bus.publish(
            Event(
                channel=EventChannel.MARKET_SNAPSHOT,
                data={"test": "data"},
                source="test",
            )
        )

        # Wait for dispatch
        await asyncio.sleep(0.1)
        await bus.stop()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        assert len(received) == 1
        assert received[0] == {"test": "data"}

    @pytest.mark.asyncio
    async def test_no_cross_channel(self):
        from event_bus import EventBus, Event, EventChannel

        bus = EventBus()
        received = []

        async def handler(event: Event):
            received.append(event.data)

        # Subscribe to ALERT but publish to MARKET_SNAPSHOT
        bus.subscribe(EventChannel.ALERT, handler)

        task = asyncio.create_task(bus.start())

        await bus.publish(
            Event(
                channel=EventChannel.MARKET_SNAPSHOT,
                data={"should": "not receive"},
                source="test",
            )
        )

        await asyncio.sleep(0.1)
        await bus.stop()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        assert len(received) == 0  # Should NOT receive cross-channel


class TestHealthMonitor:
    """Test Health Monitor."""

    def test_system_health_report(self):
        from event_bus import EventBus
        from modules.health.monitor import HealthMonitor

        bus = EventBus()
        monitor = HealthMonitor(bus)

        report = monitor.get_system_health()
        assert "status" in report
        assert "modules" in report
        assert "timestamp" in report
