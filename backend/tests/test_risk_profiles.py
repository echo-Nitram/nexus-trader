"""
Nexus AI Trader 2026 - Risk Profiles Test
Tests the 3 risk profiles (Conservative, Moderate, Aggressive)
and verifies all parameters change correctly.

Run with: pytest tests/test_risk_profiles.py -v
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from models.signals import TradeSignal, TradeAction
from modules.risk.profiles import RISK_PROFILES, get_profile, list_profiles


class TestRiskProfiles:
    """Test risk profile definitions."""

    def test_three_profiles_exist(self):
        assert "conservative" in RISK_PROFILES
        assert "moderate" in RISK_PROFILES
        assert "aggressive" in RISK_PROFILES
        assert len(RISK_PROFILES) == 3

    def test_conservative_stricter_than_moderate(self):
        c = get_profile("conservative")
        m = get_profile("moderate")
        assert c["max_risk_per_trade"] < m["max_risk_per_trade"]
        assert c["max_daily_drawdown"] < m["max_daily_drawdown"]
        assert c["max_open_positions"] < m["max_open_positions"]
        assert c["consensus_threshold"] > m["consensus_threshold"]
        assert c["position_size_multiplier"] < m["position_size_multiplier"]

    def test_aggressive_looser_than_moderate(self):
        a = get_profile("aggressive")
        m = get_profile("moderate")
        assert a["max_risk_per_trade"] > m["max_risk_per_trade"]
        assert a["max_daily_drawdown"] > m["max_daily_drawdown"]
        assert a["max_open_positions"] > m["max_open_positions"]
        assert a["consensus_threshold"] < m["consensus_threshold"]
        assert a["position_size_multiplier"] > m["position_size_multiplier"]

    def test_all_profiles_have_required_keys(self):
        required = [
            "name", "description", "max_risk_per_trade", "max_daily_drawdown",
            "max_weekly_drawdown", "max_open_positions", "consensus_threshold",
            "position_size_multiplier", "max_consecutive_losses", "kelly_fraction",
            "sl_atr_multiplier", "tp_atr_multiplier",
        ]
        for name, profile in RISK_PROFILES.items():
            for key in required:
                assert key in profile, f"Profile '{name}' missing key: {key}"

    def test_risk_values_within_bounds(self):
        for name, p in RISK_PROFILES.items():
            assert 0 < p["max_risk_per_trade"] <= 0.05, f"{name}: risk/trade out of bounds"
            assert 0 < p["max_daily_drawdown"] <= 0.10, f"{name}: daily DD out of bounds"
            assert 0 < p["max_weekly_drawdown"] <= 0.15, f"{name}: weekly DD out of bounds"
            assert 1 <= p["max_open_positions"] <= 5, f"{name}: positions out of bounds"
            assert 0.5 <= p["consensus_threshold"] <= 0.95, f"{name}: threshold out of bounds"
            assert p["sl_atr_multiplier"] > 0, f"{name}: SL multiplier must be positive"
            assert p["tp_atr_multiplier"] > p["sl_atr_multiplier"], f"{name}: TP must be > SL"

    def test_get_profile_fallback(self):
        p = get_profile("nonexistent")
        assert p["name"] == "Moderado"  # Falls back to moderate

    def test_list_profiles_returns_all(self):
        profiles = list_profiles()
        assert len(profiles) == 3
        assert "conservative" in profiles
        assert "moderate" in profiles
        assert "aggressive" in profiles


class TestRiskGuardianWithProfiles:
    """Test Risk Guardian behavior changes with profiles."""

    def _make_signal(self, action="BUY", confidence=75, entry=70000, sl=69000, size=0.5):
        return TradeSignal(
            action=TradeAction(action),
            symbol="BTC/USDT",
            confidence=confidence,
            entry_price=entry,
            stop_loss=sl,
            take_profit=entry + (entry - sl) * 2,
            position_size_pct=size,
            reasoning="Test signal for risk profile validation testing purposes",
            provider_used="test",
        )

    def test_guardian_starts_with_moderate(self):
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        assert guardian.active_profile_name == "moderate"

    def test_switch_to_conservative(self):
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        assert guardian.set_profile("conservative") is True
        assert guardian.active_profile_name == "conservative"
        assert guardian.active_profile["max_risk_per_trade"] == 0.005

    def test_switch_to_aggressive(self):
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        assert guardian.set_profile("aggressive") is True
        assert guardian.active_profile_name == "aggressive"
        assert guardian.active_profile["consensus_threshold"] == 0.60

    def test_switch_invalid_profile(self):
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        assert guardian.set_profile("ultra_aggressive") is False
        assert guardian.active_profile_name == "moderate"  # Unchanged

    @pytest.mark.asyncio
    async def test_L9_conservative_rejects_70pct(self):
        """Conservative needs 80% consensus, so 75% should be rejected."""
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        guardian.set_profile("conservative")

        signal = self._make_signal(confidence=75)
        result = await guardian.validate(signal)
        assert result is not None
        assert result["rule"] == "L9"

    @pytest.mark.asyncio
    async def test_L9_moderate_accepts_75pct(self):
        """Moderate needs 70% consensus, so 75% should pass L9."""
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        guardian.set_profile("moderate")

        signal = self._make_signal(confidence=75)
        result = await guardian.validate(signal)
        # Should not be rejected by L9 (75 > 70)
        if result:
            assert result["rule"] != "L9"

    @pytest.mark.asyncio
    async def test_L9_aggressive_accepts_65pct(self):
        """Aggressive needs 60% consensus, so 65% should pass L9."""
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)
        guardian.set_profile("aggressive")

        signal = self._make_signal(confidence=65)
        result = await guardian.validate(signal)
        if result:
            assert result["rule"] != "L9"

    @pytest.mark.asyncio
    async def test_L1_conservative_tighter_risk(self):
        """Conservative max risk is 0.5%, a 1.5% risk trade should be rejected."""
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        from models.events import PortfolioState
        bus = EventBus()
        guardian = RiskGuardian(bus)
        guardian.set_profile("conservative")
        guardian._portfolio = PortfolioState(balance_usdt=10000)

        # Entry 70000, SL 69000 = 1.43% distance, with size 0.5 = 0.71% risk
        signal = self._make_signal(confidence=85, entry=70000, sl=69000, size=0.5)
        result = await guardian.validate(signal)
        assert result is not None
        assert result["rule"] == "L1"

    @pytest.mark.asyncio
    async def test_L1_aggressive_allows_more_risk(self):
        """Aggressive allows 2% risk, same trade should pass L1."""
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        from models.events import PortfolioState
        bus = EventBus()
        guardian = RiskGuardian(bus)
        guardian.set_profile("aggressive")
        guardian._portfolio = PortfolioState(balance_usdt=10000)

        # Entry 70000, SL 69000 = 1.43% distance, with size 0.5 = 0.71% risk
        signal = self._make_signal(confidence=65, entry=70000, sl=69000, size=0.5)
        result = await guardian.validate(signal)
        # Should not be rejected by L1 (0.71% < 2%)
        if result:
            assert result["rule"] != "L1"

    def test_status_shows_profile(self):
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)

        guardian.set_profile("aggressive")
        status = guardian.get_status()
        assert status["active_profile"] == "aggressive"
        assert status["profile_name"] == "Agresivo"
        assert status["limits"]["consensus_threshold"] == 0.60
        assert status["limits"]["max_open_positions"] == 3

    def test_profile_switch_preserves_state(self):
        """Switching profile should not reset consecutive losses or pause."""
        from event_bus import EventBus
        from modules.risk.guardian import RiskGuardian
        bus = EventBus()
        guardian = RiskGuardian(bus)

        guardian._consecutive_losses = 4
        guardian.set_profile("conservative")
        assert guardian._consecutive_losses == 4  # Preserved


class TestRiskProfilesAPI:
    """Test API endpoint responses (without running server)."""

    def test_profiles_endpoint_data(self):
        profiles = list_profiles()
        for name, p in profiles.items():
            assert "name" in p
            assert "description" in p
            assert "max_risk_per_trade" in p
            assert "consensus_threshold" in p

    def test_conservative_values(self):
        p = get_profile("conservative")
        assert p["max_risk_per_trade"] == 0.005
        assert p["consensus_threshold"] == 0.80
        assert p["max_open_positions"] == 1
        assert p["sl_atr_multiplier"] == 1.0
        assert p["tp_atr_multiplier"] == 2.0

    def test_moderate_values(self):
        p = get_profile("moderate")
        assert p["max_risk_per_trade"] == 0.01
        assert p["consensus_threshold"] == 0.70
        assert p["max_open_positions"] == 2
        assert p["sl_atr_multiplier"] == 1.5
        assert p["tp_atr_multiplier"] == 3.0

    def test_aggressive_values(self):
        p = get_profile("aggressive")
        assert p["max_risk_per_trade"] == 0.02
        assert p["consensus_threshold"] == 0.60
        assert p["max_open_positions"] == 3
        assert p["sl_atr_multiplier"] == 2.0
        assert p["tp_atr_multiplier"] == 4.0
