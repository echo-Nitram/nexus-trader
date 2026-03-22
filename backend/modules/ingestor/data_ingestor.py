"""
Nexus AI Trader 2026 - Data Ingestor (Section 3.2) COMPLETE
REST API polling + Sentiment + Funding Rate + Orderbook.
Supports scalping mode: 1m candles, 5s polling.
"""

import asyncio
from collections import deque
from datetime import datetime
from typing import Optional

import ccxt

from modules.base import BaseModule
from event_bus import EventBus, Event, EventChannel
from models.events import MarketSnapshot, CandleData, Indicators
from modules.ingestor.sentiment import (
    fetch_fear_greed_index, fetch_funding_rate,
    fetch_orderbook_summary, fetch_news_sentiment,
)
from config import settings
from logger import get_logger

log = get_logger("ingestor")

BUFFER_SIZE = 200
BACKOFF_BASE = 1
BACKOFF_MAX = 60

# Dynamic config based on scalping mode
if settings.scalping_mode:
    ACTIVE_TIMEFRAMES = [settings.scalping_timeframe]  # "1m"
    POLL_INTERVAL = settings.scalping_poll_interval      # 5 seconds
    SENTIMENT_REFRESH_INTERVAL = 60  # Refresh sentiment every 60s in scalping (not every candle)
else:
    ACTIVE_TIMEFRAMES = ["1h"]
    POLL_INTERVAL = 30
    SENTIMENT_REFRESH_INTERVAL = 0  # Every candle


class DataIngestor(BaseModule):
    def __init__(self, event_bus: EventBus):
        super().__init__("data_ingestor", event_bus)
        self.symbol = settings.default_symbol
        self.exchange: Optional[ccxt.binanceusdm] = None
        self.candle_buffers: dict[str, deque] = {tf: deque(maxlen=BUFFER_SIZE) for tf in ACTIVE_TIMEFRAMES}
        self._last_candle_ts: dict[str, int] = {}
        self._backoff = BACKOFF_BASE
        self._fear_greed: int | None = None
        self._funding_rate: float | None = None
        self._sentiment_summary: str = ""
        self._orderbook: dict | None = None
        self._last_sentiment_refresh = 0.0
        self._snapshot_count = 0

    def _create_exchange(self) -> ccxt.binanceusdm:
        config = {"enableRateLimit": True, "options": {"defaultType": "future", "adjustForTimeDifference": True}}
        if settings.binance_testnet and settings.binance_api_key:
            config["apiKey"] = settings.binance_api_key
            config["secret"] = settings.binance_api_secret
            config["sandbox"] = True
        exchange = ccxt.binanceusdm(config)
        exchange.verify = True
        return exchange

    async def _run(self):
        while self._running:
            try:
                self.exchange = self._create_exchange()
                mode = "SCALPING 1m/5s" if settings.scalping_mode else "SWING 1h/30s"
                log.info(f"Connecting to Binance USDM Futures (REST API) - Mode: {mode}")
                self.exchange.load_markets()
                log.info(f"Markets loaded: {len(self.exchange.markets)} symbols")
                self._backoff = BACKOFF_BASE
                self.set_healthy()
                await self._fetch_initial_candles()
                await self._poll_loop()
            except Exception as e:
                self.set_degraded(f"Error: {e}")
                log.warning(f"Ingestor error: {e}. Retrying in {self._backoff}s...")
                await asyncio.sleep(self._backoff)
                self._backoff = min(self._backoff * 2, BACKOFF_MAX)

    async def _fetch_initial_candles(self):
        for timeframe in ACTIVE_TIMEFRAMES:
            try:
                log.info(f"Fetching initial {timeframe} candles for {self.symbol}...")
                ohlcv = self.exchange.fetch_ohlcv(self.symbol, timeframe, limit=100)
                if not ohlcv: continue
                buffer = self.candle_buffers[timeframe]
                for row in ohlcv:
                    buffer.append(CandleData(timestamp=datetime.utcfromtimestamp(row[0] / 1000), open=row[1], high=row[2], low=row[3], close=row[4], volume=row[5]))
                self._last_candle_ts[timeframe] = ohlcv[-1][0]
                log.info(f"Loaded {len(buffer)} {timeframe} candles | Latest: {buffer[-1].close}")
                await self._refresh_sentiment()
                await self._publish_snapshot(timeframe)
            except Exception as e:
                log.error(f"Error fetching initial {timeframe}: {e}")

    async def _poll_loop(self):
        import time
        while self._running:
            for timeframe in ACTIVE_TIMEFRAMES:
                try:
                    ohlcv = self.exchange.fetch_ohlcv(self.symbol, timeframe, limit=5)
                    if not ohlcv: continue
                    latest = ohlcv[-1]
                    ts = latest[0]
                    last_ts = self._last_candle_ts.get(timeframe, 0)
                    candle = CandleData(timestamp=datetime.utcfromtimestamp(ts / 1000), open=latest[1], high=latest[2], low=latest[3], close=latest[4], volume=latest[5])
                    buffer = self.candle_buffers[timeframe]
                    if buffer and buffer[-1].timestamp == candle.timestamp:
                        buffer[-1] = candle
                    else:
                        buffer.append(candle)
                    if ts != last_ts and last_ts != 0:
                        self._snapshot_count += 1
                        # In scalping mode, only refresh sentiment every 60s
                        now = time.time()
                        if now - self._last_sentiment_refresh > SENTIMENT_REFRESH_INTERVAL:
                            await self._refresh_sentiment()
                            self._last_sentiment_refresh = now
                        await self._publish_snapshot(timeframe)
                    self._last_candle_ts[timeframe] = ts
                    self.set_healthy()
                except Exception as e:
                    log.error(f"Error polling {timeframe}: {e}")
                    self.set_degraded(f"Poll error: {e}")
            await asyncio.sleep(POLL_INTERVAL)

    async def _refresh_sentiment(self):
        try:
            results = await asyncio.gather(
                fetch_fear_greed_index(),
                fetch_funding_rate(self.exchange) if self.exchange else asyncio.sleep(0),
                fetch_orderbook_summary(self.exchange, self.symbol) if self.exchange else asyncio.sleep(0),
                fetch_news_sentiment(),
                return_exceptions=True,
            )
            if not isinstance(results[0], Exception) and results[0] is not None:
                self._fear_greed = results[0]
            if not isinstance(results[1], Exception) and results[1] is not None:
                self._funding_rate = results[1]
            if not isinstance(results[2], Exception) and results[2]:
                self._orderbook = results[2]
            if not isinstance(results[3], Exception) and results[3]:
                self._sentiment_summary = results[3]
        except Exception as e:
            log.warning(f"Sentiment refresh error: {e}")

    async def _publish_snapshot(self, timeframe: str):
        buffer = self.candle_buffers[timeframe]
        if len(buffer) < 2: return
        candles_list = list(buffer)
        indicators = DataIngestor._compute_indicators(candles_list)
        snapshot = MarketSnapshot(
            symbol=self.symbol, timeframe=timeframe, candles=candles_list[-50:], indicators=indicators,
            funding_rate=self._funding_rate, fear_greed_index=self._fear_greed,
            sentiment_summary=self._sentiment_summary, timestamp=datetime.utcnow(),
        )
        await self.event_bus.publish(Event(channel=EventChannel.MARKET_SNAPSHOT, data=snapshot, source="data_ingestor"))
        if self._snapshot_count % 12 == 0 or not settings.scalping_mode:
            log.info(f"Snapshot #{self._snapshot_count}: {timeframe} ({len(snapshot.candles)} candles, FG={self._fear_greed})")

    @staticmethod
    def _compute_indicators(candles: list[CandleData]) -> Indicators:
        if len(candles) < 14: return Indicators()
        closes = [c.close for c in candles]
        return Indicators(
            rsi_14=DataIngestor._simple_rsi(closes, 14),
            atr_14=DataIngestor._simple_atr(candles, 14),
            macd_line=(r := DataIngestor._simple_macd(closes))[0], macd_signal=r[1], macd_histogram=r[2],
            bb_upper=(b := DataIngestor._simple_bb(closes, 20, 2))[0], bb_middle=b[1], bb_lower=b[2],
        )

    @staticmethod
    def _simple_rsi(closes, period=14):
        if len(closes) < period + 1: return None
        deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
        recent = deltas[-period:]
        g = sum(d for d in recent if d > 0) / period
        l = sum(-d for d in recent if d < 0) / period
        if l == 0: return 100.0
        return 100 - (100 / (1 + g / l))

    @staticmethod
    def _simple_atr(candles, period=14):
        if len(candles) < period + 1: return None
        trs = [max(candles[i].high - candles[i].low, abs(candles[i].high - candles[i-1].close), abs(candles[i].low - candles[i-1].close)) for i in range(1, len(candles))]
        return sum(trs[-period:]) / period

    @staticmethod
    def _ema(values, period):
        if len(values) < period: return []
        m = 2 / (period + 1)
        ema = [sum(values[:period]) / period]
        for p in values[period:]: ema.append((p - ema[-1]) * m + ema[-1])
        return ema

    @staticmethod
    def _simple_macd(closes):
        if len(closes) < 26: return None, None, None
        e12, e26 = DataIngestor._ema(closes, 12), DataIngestor._ema(closes, 26)
        e12 = e12[len(e12)-len(e26):]
        ml = [a-b for a, b in zip(e12, e26)]
        if len(ml) < 9: return ml[-1] if ml else None, None, None
        sig = DataIngestor._ema(ml, 9)
        if not sig: return ml[-1], None, None
        return ml[-1], sig[-1], ml[-1] - sig[-1]

    @staticmethod
    def _simple_bb(closes, period=20, std_dev=2):
        if len(closes) < period: return None, None, None
        r = closes[-period:]
        m = sum(r) / period
        s = (sum((x-m)**2 for x in r) / period) ** 0.5
        return m + std_dev*s, m, m - std_dev*s

    async def stop(self):
        await super().stop()
        log.info(f"Data Ingestor stopped. Snapshots: {self._snapshot_count}")
