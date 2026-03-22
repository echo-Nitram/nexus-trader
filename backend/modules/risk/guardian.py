"""
Nexus AI Trader 2026 - Risk Guardian (Section 3.4) **CRITICAL MODULE**
Validates EVERY order before execution. Cannot be bypassed.
Supports scalping (sl_pct/tp_pct) and swing (sl_atr/tp_atr) profiles.
"""

import json
from datetime import datetime, timedelta

from models.signals import TradeSignal, TradeAction
from models.events import RiskEvent, RiskEventType, PortfolioState
from event_bus import EventBus, Event, EventChannel
from database import get_connection
from modules.risk.profiles import RISK_PROFILES, DEFAULT_PROFILE, get_profile
from config import settings
from logger import get_logger

log = get_logger("risk")


class RiskGuardian:
    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self._portfolio = None
        self._paused_until = None
        self._consecutive_losses = 0
        self._daily_pnl = 0.0
        self._weekly_pnl = 0.0
        self._active_profile_name = DEFAULT_PROFILE
        self._profile = get_profile(DEFAULT_PROFILE)
        self.event_bus.subscribe(EventChannel.PORTFOLIO_UPDATE, self._on_portfolio_update)
        self.event_bus.subscribe(EventChannel.TRADE_SIGNAL, self._on_trade_signal)
        log.info(f"Risk Guardian initialized: {self._active_profile_name} ({self._profile['name']}) | Mode: {'scalping' if settings.scalping_mode else 'swing'}")

    @property
    def active_profile(self): return self._profile
    @property
    def active_profile_name(self): return self._active_profile_name
    @property
    def consensus_threshold(self): return self._profile["consensus_threshold"]

    def set_profile(self, name):
        if name not in RISK_PROFILES: return False
        old = self._active_profile_name
        self._active_profile_name = name
        self._profile = get_profile(name)
        log.info(f"Profile switched: {old} -> {name} ({self._profile['name']})")
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(self.event_bus.publish(Event(channel=EventChannel.ALERT, data={"level": "warning", "message": f"Risk profile: {self._profile['name']} ({name})"}, source="risk_guardian")))
        except: pass
        return True

    async def _on_portfolio_update(self, event):
        self._portfolio = event.data
        self._daily_pnl = event.data.daily_pnl_pct
        self._weekly_pnl = event.data.weekly_pnl_pct

    async def _on_trade_signal(self, event):
        signal = event.data
        log.info(f">>> RECEIVED signal: {signal.action.value} {signal.symbol} | Conf: {signal.confidence}% | Source: {event.source}")
        if signal.action == TradeAction.HOLD:
            log.info(f">>> Signal is HOLD, skipping validation")
            return
        rejection = await self.validate(signal)
        if rejection:
            log.warning(f">>> REJECTED: {rejection['rule']} - {rejection['reason']}")
            await self._log_risk_event(rejection)
            await self.event_bus.publish(Event(channel=EventChannel.RISK_EVENT, data=rejection, source="risk_guardian"))
            return
        signal.position_size_pct = min(signal.position_size_pct * self._profile["position_size_multiplier"], 1.0)
        log.info(f">>> APPROVED [{self._active_profile_name}]: {signal.action.value} {signal.symbol} | Conf: {signal.confidence:.0f}% | Size: {signal.position_size_pct:.2f}")
        await self.event_bus.publish(Event(channel=EventChannel.APPROVED_ORDER, data=signal, source="risk_guardian"))

    async def validate(self, signal):
        if self._paused_until and datetime.utcnow() < self._paused_until:
            remaining = (self._paused_until - datetime.utcnow()).total_seconds() / 3600
            return {"rule": "PAUSE", "reason": f"Paused. Resumes in {remaining:.1f}h", "action": "REJECT", "priority": "CRITICAL"}
        for check in [self._L1_max_loss, self._L2_stop_loss, self._L3_max_positions, self._L4_daily_drawdown, self._L5_weekly_drawdown, self._L6_correlation, self._L7_consecutive_losses, self._L8_extended_losses, self._L9_confidence, self._L10_spread, self._L11_incoherence]:
            r = check(signal)
            if r:
                log.info(f">>> Rule {r['rule']} triggered: {r['reason']}")
                return r
        return None

    def _L1_max_loss(self, s):
        if not self._portfolio or self._portfolio.balance_usdt <= 0: return None
        if s.entry_price and s.stop_loss:
            loss = abs(s.entry_price - s.stop_loss) / s.entry_price
            risk = loss * s.position_size_pct
            limit = self._profile["max_risk_per_trade"]
            if risk > limit: return {"rule": "L1", "reason": f"Risk {risk:.3%} > {limit:.1%}", "action": "REJECT", "priority": "CRITICAL"}

    def _L2_stop_loss(self, s):
        if s.action in (TradeAction.BUY, TradeAction.SELL):
            if s.stop_loss is None: return {"rule": "L2", "reason": "SL mandatory", "action": "REJECT", "priority": "CRITICAL"}
            if s.entry_price:
                dist = abs(s.entry_price - s.stop_loss) / s.entry_price
                if dist > 0.03: return {"rule": "L2", "reason": f"SL {dist:.2%} > 3%", "action": "REJECT", "priority": "CRITICAL"}

    def _L3_max_positions(self, s):
        if self._portfolio:
            limit = self._profile["max_open_positions"]
            if self._portfolio.open_positions >= limit: return {"rule": "L3", "reason": f"Max {limit} positions", "action": "WAIT", "priority": "HIGH"}

    def _L4_daily_drawdown(self, s):
        limit = self._profile["max_daily_drawdown"] * 100
        if abs(self._daily_pnl) > limit:
            self._paused_until = datetime.utcnow() + timedelta(hours=24)
            return {"rule": "L4", "reason": f"DD {self._daily_pnl:.2f}%>{limit:.0f}%", "action": "PAUSE_24H", "priority": "HIGH"}

    def _L5_weekly_drawdown(self, s):
        limit = self._profile["max_weekly_drawdown"] * 100
        if abs(self._weekly_pnl) > limit:
            self._paused_until = datetime.utcnow() + timedelta(days=7)
            return {"rule": "L5", "reason": f"Weekly DD {self._weekly_pnl:.2f}%>{limit:.0f}%", "action": "PAUSE_7D", "priority": "HIGH"}

    def _L6_correlation(self, s):
        if self._portfolio and self._portfolio.positions:
            if s.symbol in [p.get("symbol") for p in self._portfolio.positions]:
                return {"rule": "L6", "reason": f"Already open: {s.symbol}", "action": "REJECT", "priority": "MEDIUM"}

    def _L7_consecutive_losses(self, s):
        limit = self._profile["max_consecutive_losses"]
        if self._consecutive_losses >= limit:
            s.position_size_pct *= 0.5
            log.warning(f"L7: {self._consecutive_losses} losses, halved")

    def _L8_extended_losses(self, s):
        if self._consecutive_losses >= self._profile["max_consecutive_losses"] + 2:
            self._paused_until = datetime.utcnow() + timedelta(hours=48)
            return {"rule": "L8", "reason": f"{self._consecutive_losses} losses, pausing 48h", "action": "PAUSE_48H", "priority": "HIGH"}

    def _L9_confidence(self, s):
        threshold = self._profile["consensus_threshold"] * 100
        if s.confidence < threshold: return {"rule": "L9", "reason": f"Conf {s.confidence:.1f}%<{threshold:.0f}%", "action": "REJECT", "priority": "MEDIUM"}

    def _L10_spread(self, s): return None

    def _L11_incoherence(self, s):
        v = s.agent_votes
        if not v: return None
        tech = v.get("technical", "").split("(")[0]
        sent = v.get("sentiment", "").split("(")[0]
        if tech and sent and ((tech == "BUY" and sent == "SELL") or (tech == "SELL" and sent == "BUY")):
            return {"rule": "L11", "reason": f"Tech={tech} vs Sent={sent}", "action": "REJECT", "priority": "HIGH"}

    def record_trade_result(self, pnl_pct):
        self._consecutive_losses = self._consecutive_losses + 1 if pnl_pct < 0 else 0

    async def kill_switch(self):
        self._paused_until = datetime(2099, 12, 31)
        log.critical("KILL SWITCH ACTIVATED")
        await self.event_bus.publish(Event(channel=EventChannel.ALERT, data={"level": "critical", "message": "KILL SWITCH activated"}, source="risk_guardian"))

    def resume_trading(self):
        self._paused_until = None
        log.info("Trading resumed")

    async def _log_risk_event(self, rejection):
        try:
            balance = self._portfolio.balance_usdt if self._portfolio else 0
            etype = {"REJECT": "REJECTION", "WAIT": "REJECTION", "PAUSE_24H": "PAUSE", "PAUSE_48H": "PAUSE", "PAUSE_7D": "DRAWDOWN_LIMIT"}.get(rejection["action"], "REJECTION")
            conn = get_connection()
            conn.execute("INSERT INTO risk_events (event_type, rule_triggered, details, balance_at_event) VALUES (?,?,?,?)", (etype, rejection["rule"], json.dumps(rejection), balance))
            conn.commit(); conn.close()
        except Exception as e:
            log.error(f"Failed to log risk event: {e}")

    def get_status(self):
        p = self._profile
        limits = {
            "max_risk_per_trade": p["max_risk_per_trade"],
            "max_daily_drawdown": p["max_daily_drawdown"],
            "max_weekly_drawdown": p["max_weekly_drawdown"],
            "max_open_positions": p["max_open_positions"],
            "consensus_threshold": p["consensus_threshold"],
            "position_size_multiplier": p["position_size_multiplier"],
        }
        if "sl_pct" in p:
            limits["sl_pct"] = p["sl_pct"]
            limits["tp_pct"] = p["tp_pct"]
            limits["leverage"] = p.get("leverage", 1)
        else:
            limits["sl_atr_multiplier"] = p.get("sl_atr_multiplier", 1.5)
            limits["tp_atr_multiplier"] = p.get("tp_atr_multiplier", 3.0)

        return {
            "active_profile": self._active_profile_name,
            "profile_name": p["name"],
            "mode": "scalping" if settings.scalping_mode else "swing",
            "paused": self._paused_until is not None and datetime.utcnow() < self._paused_until,
            "paused_until": self._paused_until.isoformat() if self._paused_until else None,
            "consecutive_losses": self._consecutive_losses,
            "daily_pnl_pct": self._daily_pnl,
            "weekly_pnl_pct": self._weekly_pnl,
            "limits": limits,
        }
