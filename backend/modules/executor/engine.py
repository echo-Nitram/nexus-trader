"""
Nexus AI Trader 2026 - Execution Engine (Section 3.5) COMPLETE
Paper trading + Live trading. Position Monitor for SL/TP.
Scalping mode: 10x leverage, 5s monitoring, percentage-based SL/TP.
"""

import json
import random
import asyncio
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

import ccxt

from models.signals import TradeSignal, TradeAction
from models.events import OrderResult, OrderStatus
from event_bus import EventBus, Event, EventChannel
from database import get_connection
from config import settings
from logger import get_logger

log = get_logger("executor")

_executor = ThreadPoolExecutor(max_workers=1)
MAX_RETRIES = 3
RETRY_BACKOFF = [1, 2, 4]

# Monitor interval based on mode
MONITOR_INTERVAL = settings.scalping_position_monitor_interval if settings.scalping_mode else 30


class ExecutionEngine:
    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self._trade_counter = 0
        self._exchange = None
        self._monitoring = False
        self._data_ingestor = None
        self._leverage = settings.scalping_leverage if settings.scalping_mode else 1
        self._starting_balance = settings.scalping_starting_balance if settings.scalping_mode else 10000.0
        self.event_bus.subscribe(EventChannel.APPROVED_ORDER, self._on_approved_order)

    def set_data_ingestor(self, ingestor):
        self._data_ingestor = ingestor

    def _get_current_price(self):
        if self._data_ingestor:
            tf = settings.scalping_timeframe if settings.scalping_mode else "1h"
            buf = self._data_ingestor.candle_buffers.get(tf)
            if buf and len(buf) > 0:
                return buf[-1].close
        return None

    def _ensure_exchange(self):
        if self._exchange is None and not settings.paper_trading:
            config = {"apiKey": settings.binance_api_key, "secret": settings.binance_api_secret, "enableRateLimit": True, "options": {"defaultType": "future", "adjustForTimeDifference": True}}
            if settings.binance_testnet: config["sandbox"] = True
            self._exchange = ccxt.binanceusdm(config)
            self._exchange.load_markets()
            log.info(f"Exchange initialized | Leverage: {self._leverage}x")

    async def start_position_monitor(self):
        self._monitoring = True
        log.info(f"Position Monitor started (checking SL/TP every {MONITOR_INTERVAL}s)")
        while self._monitoring:
            try:
                await self._check_open_positions()
            except Exception as e:
                log.error(f"Position monitor error: {e}")
            await asyncio.sleep(MONITOR_INTERVAL)

    def stop_monitoring(self):
        self._monitoring = False

    async def _check_open_positions(self):
        price = self._get_current_price()
        if price is None: return
        try:
            conn = get_connection()
            rows = conn.execute("SELECT id, symbol, side, entry_price, stop_loss, take_profit, quantity, fees_usd FROM trades WHERE status='OPEN'").fetchall()
            conn.close()
        except Exception as e:
            log.error(f"Failed to read open trades: {e}")
            return
        for t in rows:
            tid, sym, side, entry, sl, tp, qty, fees = t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7] or 0
            exit_price = exit_reason = None
            if side == "BUY":
                if sl and price <= sl: exit_price, exit_reason = sl, "stop_loss"
                elif tp and price >= tp: exit_price, exit_reason = tp, "take_profit"
            else:
                if sl and price >= sl: exit_price, exit_reason = sl, "stop_loss"
                elif tp and price <= tp: exit_price, exit_reason = tp, "take_profit"
            if exit_price:
                await self._close_trade(tid, sym, side, entry, exit_price, exit_reason, qty, fees)

    async def _close_trade(self, trade_id, symbol, side, entry, exit_price, reason, quantity, entry_fees):
        pnl_pct = (exit_price - entry) / entry * 100 if side == "BUY" else (entry - exit_price) / entry * 100
        # With leverage, PnL is amplified
        effective_pnl_pct = pnl_pct * self._leverage
        position_value = self._starting_balance * quantity  # quantity is fraction of balance
        pnl_usd = position_value * effective_pnl_pct / 100
        exit_fees = abs(exit_price * quantity * 0.0006)
        total_fees = entry_fees + exit_fees

        log.info(f"CLOSED #{trade_id}: {side} {symbol} | {entry:.2f}->{exit_price:.2f} | PnL: {pnl_pct:+.3f}% (x{self._leverage}={effective_pnl_pct:+.2f}%) ${pnl_usd:+.2f} | {reason}")

        try:
            conn = get_connection()
            conn.execute("UPDATE trades SET exit_price=?, pnl_pct=?, pnl_usd=?, fees_usd=?, status='CLOSED', closed_at=? WHERE id=?",
                (exit_price, round(effective_pnl_pct, 4), round(pnl_usd, 4), round(total_fees, 4), datetime.utcnow().isoformat(), trade_id))
            conn.commit()
            conn.close()
        except Exception as e:
            log.error(f"Failed to close trade: {e}")
            return

        emoji = "+" if pnl_usd > 0 else ""
        await self.event_bus.publish(Event(
            channel=EventChannel.ALERT,
            data={"level": "info", "message": f"{'WIN' if pnl_usd>0 else 'LOSS'}: {side} {symbol} | {entry:.2f}->{exit_price:.2f} | {effective_pnl_pct:+.2f}% ({emoji}${pnl_usd:.2f}) | {reason.upper()} | Lev: {self._leverage}x"},
            source="execution_engine",
        ))

    async def _on_approved_order(self, event):
        signal = event.data
        if signal.action == TradeAction.HOLD: return
        log.info(f"Executing: {signal.action.value} {signal.symbol} @ {signal.entry_price} | SL: {signal.stop_loss} | TP: {signal.take_profit} | Lev: {self._leverage}x")
        if settings.paper_trading:
            result = await self._paper_execute(signal)
        else:
            result = await self._live_execute(signal)
        await self._save_trade(signal, result)
        await self.event_bus.publish(Event(channel=EventChannel.ORDER_RESULT, data=result, source="execution_engine"))
        mode = "SCALP" if settings.scalping_mode else "PAPER"
        await self.event_bus.publish(Event(
            channel=EventChannel.ALERT,
            data={"level": "info", "message": f"{mode}: {signal.action.value} {signal.symbol} @ {result.executed_price or signal.entry_price:.2f} | SL:{signal.stop_loss:.2f} TP:{signal.take_profit:.2f} | Conf:{signal.confidence:.0f}% | Lev:{self._leverage}x"},
            source="execution_engine",
        ))

    async def _paper_execute(self, signal):
        self._trade_counter += 1
        slippage = random.uniform(0.0001, 0.0003)
        ep = signal.entry_price * (1 + slippage if signal.action == TradeAction.BUY else 1 - slippage)
        fees = ep * signal.position_size_pct * 0.0004
        log.info(f"PAPER #{self._trade_counter}: {signal.action.value} {signal.symbol} @ {ep:.2f} | Lev: {self._leverage}x")
        return OrderResult(symbol=signal.symbol, side=signal.action.value, status=OrderStatus.FILLED, requested_price=signal.entry_price, executed_price=ep, quantity=signal.position_size_pct, slippage_pct=slippage*100, fees_usd=fees, exchange_order_id=f"PAPER-{self._trade_counter}")

    async def _live_execute(self, signal):
        self._ensure_exchange()
        sym = signal.symbol if signal.symbol in self._exchange.markets else f"{signal.symbol}:USDT"
        side = "buy" if signal.action == TradeAction.BUY else "sell"
        amount = signal.position_size_pct
        for attempt in range(MAX_RETRIES):
            try:
                loop = asyncio.get_event_loop()
                order = await loop.run_in_executor(_executor, lambda: self._exchange.create_order(symbol=sym, type="market", side=side, amount=amount))
                ep = order.get("average", order.get("price", signal.entry_price))
                filled = order.get("filled", amount)
                fees_raw = order.get("fee", {})
                fees_usd = fees_raw.get("cost", 0) if fees_raw else 0
                oid = order.get("id", "?")
                slip = abs(ep - signal.entry_price) / signal.entry_price * 100 if ep and signal.entry_price else 0
                log.info(f"LIVE: {side.upper()} {sym} @ {ep} | Slip: {slip:.4f}% | Fees: ${fees_usd:.4f}")
                return OrderResult(symbol=signal.symbol, side=signal.action.value, status=OrderStatus.FILLED, requested_price=signal.entry_price, executed_price=ep, quantity=filled, slippage_pct=slip, fees_usd=fees_usd, exchange_order_id=str(oid))
            except (ccxt.NetworkError, ccxt.ExchangeNotAvailable) as e:
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(RETRY_BACKOFF[attempt])
                else:
                    return OrderResult(symbol=signal.symbol, side=signal.action.value, status=OrderStatus.ERROR, requested_price=signal.entry_price or 0, quantity=amount, error_message=str(e))
            except Exception as e:
                return OrderResult(symbol=signal.symbol, side=signal.action.value, status=OrderStatus.ERROR, requested_price=signal.entry_price or 0, quantity=amount, error_message=str(e))

    async def _save_trade(self, signal, result):
        try:
            conn = get_connection()
            conn.execute("INSERT INTO trades (symbol, side, entry_price, quantity, stop_loss, take_profit, confidence, reasoning, agent_votes, provider_used, status, exchange_order_id, slippage_pct, fees_usd) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (signal.symbol, signal.action.value, result.executed_price or signal.entry_price, result.quantity, signal.stop_loss, signal.take_profit, int(signal.confidence), signal.reasoning[:500], json.dumps(signal.agent_votes), signal.provider_used, "OPEN", result.exchange_order_id, result.slippage_pct, result.fees_usd))
            conn.commit()
            conn.close()
        except Exception as e:
            log.error(f"Failed to save trade: {e}")

    def get_status(self):
        return {"paper_trading": settings.paper_trading, "scalping_mode": settings.scalping_mode, "leverage": self._leverage, "trade_count": self._trade_counter, "monitoring": self._monitoring, "monitor_interval": MONITOR_INTERVAL, "starting_balance": self._starting_balance}
