"""
Nexus AI Trader 2026 - Backtester Engine (Section 3.9)
"""

import asyncio
import math
import random
from datetime import datetime, timedelta
from typing import Optional
from concurrent.futures import ThreadPoolExecutor

import ccxt

from config import settings
from models.events import MarketSnapshot, CandleData, Indicators
from models.signals import TradeSignal, TradeAction
from modules.ingestor.data_ingestor import DataIngestor
from logger import get_logger

log = get_logger("backtester")

MAKER_FEE = 0.0004
TAKER_FEE = 0.0006
SLIPPAGE_MIN = 0.0001
SLIPPAGE_MAX = 0.0005
_executor = ThreadPoolExecutor(max_workers=2)


class BacktestResult:
    def __init__(self):
        self.trades, self.equity_curve, self.timestamps = [], [], []
        self.starting_balance = self.ending_balance = 0.0
        self.total_trades = self.winning_trades = self.losing_trades = 0
        self.total_fees = self.max_drawdown = 0.0
        self.sharpe_ratio = self.sortino_ratio = self.calmar_ratio = self.profit_factor = 0.0
        self.win_rate = self.avg_win = self.avg_loss = 0.0
        self.buy_hold_return = self.strategy_return = 0.0
        self.provider_used = self.symbol = self.timeframe = ""
        self.period_days = 0
        self.duration_seconds = 0.0

    def to_dict(self):
        return {
            "summary": {"symbol": self.symbol, "timeframe": self.timeframe, "period_days": self.period_days, "provider": self.provider_used, "duration_seconds": round(self.duration_seconds, 1)},
            "performance": {"starting_balance": self.starting_balance, "ending_balance": round(self.ending_balance, 2), "strategy_return_pct": round(self.strategy_return, 2), "buy_hold_return_pct": round(self.buy_hold_return, 2), "alpha_pct": round(self.strategy_return - self.buy_hold_return, 2)},
            "trades": {"total": self.total_trades, "winners": self.winning_trades, "losers": self.losing_trades, "win_rate_pct": round(self.win_rate, 2), "avg_win_pct": round(self.avg_win, 2), "avg_loss_pct": round(self.avg_loss, 2), "profit_factor": round(self.profit_factor, 2), "total_fees_usd": round(self.total_fees, 4)},
            "risk_metrics": {"max_drawdown_pct": round(self.max_drawdown, 2), "sharpe_ratio": round(self.sharpe_ratio, 2), "sortino_ratio": round(self.sortino_ratio, 2), "calmar_ratio": round(self.calmar_ratio, 2)},
            "equity_curve": self.equity_curve[-50:],
            "trade_log": self.trades[-20:],
        }


class BacktesterEngine:
    def __init__(self):
        self._running = False
        self._progress = 0.0
        self._last_result: Optional[BacktestResult] = None

    async def run_backtest(self, symbol="BTC/USDT", timeframe="1h", days=30, starting_balance=10000.0, use_ai=False) -> BacktestResult:
        self._running = True
        self._progress = 0
        start_time = datetime.utcnow()
        result = BacktestResult()
        result.symbol = symbol
        result.timeframe = timeframe
        result.period_days = days
        result.starting_balance = starting_balance
        result.provider_used = "simple_rsi" if not use_ai else "claude"

        log.info(f"Backtest starting: {symbol} {timeframe} | {days} days | ${starting_balance}")

        try:
            loop = asyncio.get_event_loop()
            candles = await loop.run_in_executor(_executor, self._fetch_historical_sync, symbol, timeframe, days)
            if len(candles) < 50:
                raise ValueError(f"Not enough data: {len(candles)} candles (need 50+)")
            log.info(f"Loaded {len(candles)} historical candles")

            balance = starting_balance
            position = None
            equity_curve = [balance]
            peak_balance = balance
            max_dd = 0.0
            returns, total_fees, trades = [], 0.0, []
            first_price, last_price = candles[49].close, candles[-1].close
            total_steps = len(candles) - 50

            for i in range(50, len(candles)):
                self._progress = (i - 50) / total_steps * 100
                current = candles[i]
                history = candles[max(0, i - 50):i]

                if position:
                    cr = self._check_exit(position, current)
                    if cr:
                        pnl_usd = balance * position["size_frac"] * cr["pnl_pct"] / 100
                        fee = abs(cr["exit_price"] * position["size_frac"]) * TAKER_FEE
                        total_fees += fee
                        balance += pnl_usd - fee
                        cr["balance_after"] = round(balance, 2)
                        trades.append(cr)
                        returns.append(cr["pnl_pct"] / 100)
                        position = None

                if position is None:
                    sig = self._rsi_signal(history, symbol)
                    if sig and sig.action != TradeAction.HOLD:
                        slip = random.uniform(SLIPPAGE_MIN, SLIPPAGE_MAX)
                        entry = current.close * (1 + slip if sig.action == TradeAction.BUY else 1 - slip)
                        fee = entry * 0.01 * MAKER_FEE
                        total_fees += fee
                        balance -= fee
                        position = {"side": sig.action.value, "entry_price": entry, "stop_loss": sig.stop_loss, "take_profit": sig.take_profit, "size_frac": 0.01, "entry_time": current.timestamp.isoformat()}

                equity_curve.append(round(balance, 2))
                if balance > peak_balance: peak_balance = balance
                dd = (peak_balance - balance) / peak_balance * 100
                if dd > max_dd: max_dd = dd

            if position:
                pnl_pct = self._calc_pnl(position, candles[-1].close)
                balance += balance * position["size_frac"] * pnl_pct / 100
                trades.append({"side": position["side"], "entry_price": round(position["entry_price"], 2), "exit_price": round(candles[-1].close, 2), "pnl_pct": round(pnl_pct, 2), "exit_reason": "backtest_end", "balance_after": round(balance, 2)})

            result.ending_balance = balance
            result.equity_curve = equity_curve
            result.trades = trades
            result.total_trades = len(trades)
            result.total_fees = total_fees
            result.max_drawdown = max_dd
            w = [t for t in trades if t.get("pnl_pct", 0) > 0]
            l = [t for t in trades if t.get("pnl_pct", 0) <= 0]
            result.winning_trades, result.losing_trades = len(w), len(l)
            result.win_rate = (len(w) / len(trades) * 100) if trades else 0
            result.avg_win = (sum(t["pnl_pct"] for t in w) / len(w)) if w else 0
            result.avg_loss = (sum(t["pnl_pct"] for t in l) / len(l)) if l else 0
            gp = sum(t["pnl_pct"] for t in w) if w else 0
            gl = abs(sum(t["pnl_pct"] for t in l)) if l else 0.001
            result.profit_factor = gp / gl
            result.strategy_return = (balance - starting_balance) / starting_balance * 100
            result.buy_hold_return = (last_price - first_price) / first_price * 100
            if returns and len(returns) >= 2:
                result.sharpe_ratio = self._sharpe(returns)
                result.sortino_ratio = self._sortino(returns)
                if max_dd > 0: result.calmar_ratio = (result.strategy_return * 365 / max(days, 1)) / max_dd

            result.duration_seconds = (datetime.utcnow() - start_time).total_seconds()
            self._last_result = result
            self._progress = 100
            log.info(f"Backtest done: {len(trades)} trades | Return: {result.strategy_return:.2f}% vs B&H: {result.buy_hold_return:.2f}% | Sharpe: {result.sharpe_ratio:.2f} | DD: {result.max_drawdown:.2f}% | WR: {result.win_rate:.0f}% | {result.duration_seconds:.1f}s")
            return result
        except Exception as e:
            log.error(f"Backtest failed: {e}", exc_info=True)
            raise
        finally:
            self._running = False

    def _fetch_historical_sync(self, symbol: str, timeframe: str, days: int) -> list[CandleData]:
        """Download historical data. Resolves BTC/USDT -> BTC/USDT:USDT for futures."""
        exchange = ccxt.binanceusdm({"enableRateLimit": True})
        log.info("Loading Binance USDM markets...")
        exchange.load_markets()
        log.info(f"Markets loaded: {len(exchange.markets)} symbols")

        # Resolve symbol for futures: BTC/USDT -> BTC/USDT:USDT
        fetch_symbol = symbol
        if symbol not in exchange.markets:
            candidates = [f"{symbol}:USDT", symbol.replace("/", "") + ".P"]
            for c in candidates:
                if c in exchange.markets:
                    fetch_symbol = c
                    break
            else:
                base = symbol.split("/")[0] if "/" in symbol else symbol
                for s in exchange.markets:
                    if s.startswith(f"{base}/USDT"):
                        fetch_symbol = s
                        break
        log.info(f"Symbol resolved: {symbol} -> {fetch_symbol}")

        since = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)
        all_candles = []
        current_since = since
        log.info(f"Downloading {days} days of {fetch_symbol} {timeframe}...")

        while True:
            try:
                ohlcv = exchange.fetch_ohlcv(fetch_symbol, timeframe, since=current_since, limit=1000)
            except Exception as e:
                log.error(f"CCXT fetch error: {e}")
                break
            if not ohlcv: break
            for row in ohlcv:
                all_candles.append(CandleData(timestamp=datetime.utcfromtimestamp(row[0] / 1000), open=row[1], high=row[2], low=row[3], close=row[4], volume=row[5]))
            if len(ohlcv) < 1000: break
            current_since = ohlcv[-1][0] + 1

        log.info(f"Downloaded {len(all_candles)} candles")
        return all_candles

    def _rsi_signal(self, history, symbol):
        ind = DataIngestor._compute_indicators(history)
        rsi = ind.rsi_14
        if rsi is None: return None
        p, atr = history[-1].close, ind.atr_14 or (history[-1].close * 0.02)
        if rsi < 30:
            return TradeSignal(action=TradeAction.BUY, symbol=symbol, confidence=min(95, 70 + (30 - rsi)), entry_price=p, stop_loss=p - atr * 1.5, take_profit=p + atr * 3.0, position_size_pct=0.5, reasoning=f"RSI oversold at {rsi:.1f} - buy signal", provider_used="simple_rsi")
        elif rsi > 70:
            return TradeSignal(action=TradeAction.SELL, symbol=symbol, confidence=min(95, 70 + (rsi - 70)), entry_price=p, stop_loss=p + atr * 1.5, take_profit=p - atr * 3.0, position_size_pct=0.5, reasoning=f"RSI overbought at {rsi:.1f} - sell signal", provider_used="simple_rsi")
        return None

    def _check_exit(self, pos, candle):
        sl, tp, side = pos.get("stop_loss"), pos.get("take_profit"), pos["side"]
        ep = reason = None
        if side == "BUY":
            if sl and candle.low <= sl: ep, reason = sl, "stop_loss"
            elif tp and candle.high >= tp: ep, reason = tp, "take_profit"
        else:
            if sl and candle.high >= sl: ep, reason = sl, "stop_loss"
            elif tp and candle.low <= tp: ep, reason = tp, "take_profit"
        if ep is None: return None
        return {"side": side, "entry_price": round(pos["entry_price"], 2), "exit_price": round(ep, 2), "pnl_pct": round(self._calc_pnl(pos, ep), 2), "exit_reason": reason, "entry_time": pos.get("entry_time"), "exit_time": candle.timestamp.isoformat()}

    @staticmethod
    def _calc_pnl(pos, ep):
        e = pos["entry_price"]
        return (ep - e) / e * 100 if pos["side"] == "BUY" else (e - ep) / e * 100

    @staticmethod
    def _sharpe(ret, rf=0.0):
        if len(ret) < 2: return 0
        m = sum(ret) / len(ret)
        v = sum((r - m) ** 2 for r in ret) / (len(ret) - 1)
        return (m - rf) / (math.sqrt(v) or 0.0001) * math.sqrt(252)

    @staticmethod
    def _sortino(ret, rf=0.0):
        if len(ret) < 2: return 0
        m = sum(ret) / len(ret)
        d = [r for r in ret if r < 0]
        if not d: return 10.0
        return (m - rf) / (math.sqrt(sum(r**2 for r in d) / len(d)) or 0.0001) * math.sqrt(252)

    def get_status(self):
        return {"running": self._running, "progress": round(self._progress, 1), "last_result": self._last_result.to_dict() if self._last_result else None}
