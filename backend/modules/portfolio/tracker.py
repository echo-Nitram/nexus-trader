"""
Nexus AI Trader 2026 - Portfolio Tracker (Section 3.6)
Supports scalping ($100) and swing ($10,000) starting balances.
"""

import math
from datetime import datetime

from models.events import PortfolioState, OrderResult, OrderStatus
from event_bus import EventBus, Event, EventChannel
from database import get_connection
from config import settings
from logger import get_logger

log = get_logger("portfolio")

# Dynamic starting balance based on mode
PAPER_STARTING_BALANCE = settings.scalping_starting_balance if settings.scalping_mode else 10000.0


class PortfolioTracker:
    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self.balance = PAPER_STARTING_BALANCE
        self.open_positions = []
        self.closed_trades = []
        self.total_trades = 0
        self.winning_trades = 0
        self.total_pnl = 0.0
        self._daily_pnl = 0.0
        self._weekly_pnl = 0.0
        self._peak_balance = PAPER_STARTING_BALANCE
        self._max_drawdown = 0.0
        self._returns = []
        self._last_snapshot = None
        self.event_bus.subscribe(EventChannel.ORDER_RESULT, self._on_order_result)

    async def _on_order_result(self, event):
        result = event.data
        if result.status != OrderStatus.FILLED: return
        position = {"symbol": result.symbol, "side": result.side, "entry_price": result.executed_price, "quantity": result.quantity, "order_id": result.exchange_order_id, "opened_at": datetime.utcnow().isoformat(), "stop_loss": None, "take_profit": None}
        self.open_positions.append(position)
        self.total_trades += 1
        if result.fees_usd: self.balance -= result.fees_usd
        leverage = settings.scalping_leverage if settings.scalping_mode else 1
        log.info(f"Position opened: {result.side} {result.symbol} @ {result.executed_price} | Balance: ${self.balance:.2f} | Lev: {leverage}x | Open: {len(self.open_positions)}")
        if self.balance > self._peak_balance: self._peak_balance = self.balance
        dd = (self._peak_balance - self.balance) / self._peak_balance * 100
        if dd > self._max_drawdown: self._max_drawdown = dd
        await self._publish_state()

    def record_closed_trade(self, pnl_pct, pnl_usd):
        self.balance += pnl_usd
        self._returns.append(pnl_pct / 100)
        if pnl_pct > 0: self.winning_trades += 1
        self.total_pnl += pnl_pct
        if self.balance > self._peak_balance: self._peak_balance = self.balance
        dd = (self._peak_balance - self.balance) / self._peak_balance * 100
        if dd > self._max_drawdown: self._max_drawdown = dd
        self.closed_trades.append({"pnl_pct": pnl_pct, "pnl_usd": pnl_usd, "timestamp": datetime.utcnow().isoformat()})

    async def _publish_state(self):
        state = PortfolioState(balance_usdt=self.balance, unrealized_pnl=0.0, open_positions=len(self.open_positions), daily_pnl_pct=self._daily_pnl, weekly_pnl_pct=self._weekly_pnl, positions=self.open_positions)
        await self.event_bus.publish(Event(channel=EventChannel.PORTFOLIO_UPDATE, data=state, source="portfolio_tracker"))

    def calc_sharpe(self, rf=0.0):
        if len(self._returns) < 2: return 0
        m = sum(self._returns) / len(self._returns)
        v = sum((r-m)**2 for r in self._returns) / (len(self._returns)-1)
        return (m-rf) / (math.sqrt(v) or 0.0001) * math.sqrt(252)

    def calc_sortino(self, rf=0.0):
        if len(self._returns) < 2: return 0
        m = sum(self._returns) / len(self._returns)
        d = [r for r in self._returns if r < 0]
        if not d: return 10.0
        return (m-rf) / (math.sqrt(sum(r**2 for r in d)/len(d)) or 0.0001) * math.sqrt(252)

    def calc_calmar(self):
        if self._max_drawdown == 0 or not self._returns: return 0
        return ((self.balance - PAPER_STARTING_BALANCE) / PAPER_STARTING_BALANCE * 100) / self._max_drawdown

    def calc_profit_factor(self):
        gp = sum(t["pnl_pct"] for t in self.closed_trades if t["pnl_pct"] > 0)
        gl = abs(sum(t["pnl_pct"] for t in self.closed_trades if t["pnl_pct"] <= 0))
        return gp / gl if gl > 0 else 0

    def get_status(self):
        wr = (self.winning_trades / self.total_trades * 100) if self.total_trades > 0 else 0
        return {
            "balance_usdt": round(self.balance, 2),
            "starting_balance": PAPER_STARTING_BALANCE,
            "leverage": settings.scalping_leverage if settings.scalping_mode else 1,
            "scalping_mode": settings.scalping_mode,
            "open_positions": len(self.open_positions),
            "positions": self.open_positions,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "win_rate": round(wr, 1),
            "total_pnl_pct": round(self.total_pnl, 2),
            "daily_pnl_pct": round(self._daily_pnl, 2),
            "weekly_pnl_pct": round(self._weekly_pnl, 2),
            "max_drawdown_pct": round(self._max_drawdown, 2),
            "metrics": {
                "sharpe_ratio": round(self.calc_sharpe(), 2),
                "sortino_ratio": round(self.calc_sortino(), 2),
                "calmar_ratio": round(self.calc_calmar(), 2),
                "profit_factor": round(self.calc_profit_factor(), 2),
            },
        }
