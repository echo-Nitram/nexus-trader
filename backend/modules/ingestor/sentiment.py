"""
Nexus AI Trader 2026 - Sentiment Data Fetcher
Fetches Fear & Greed Index, Funding Rate, and news sentiment.
All APIs are free and don't require authentication.
"""

import asyncio
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

import httpx

from logger import get_logger

log = get_logger("sentiment")

_executor = ThreadPoolExecutor(max_workers=2)

FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=1&format=json"
COINGECKO_GLOBAL_URL = "https://api.coingecko.com/api/v3/global"


async def fetch_fear_greed_index() -> int | None:
    """Fetch the Crypto Fear & Greed Index (0-100). Free API, no key needed."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(FEAR_GREED_URL)
            resp.raise_for_status()
            data = resp.json()
            value = int(data["data"][0]["value"])
            classification = data["data"][0]["value_classification"]
            log.info(f"Fear & Greed Index: {value} ({classification})")
            return value
    except Exception as e:
        log.warning(f"Failed to fetch Fear & Greed Index: {e}")
        return None


async def fetch_funding_rate(exchange) -> float | None:
    """Fetch current funding rate from Binance via CCXT."""
    try:
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(
            _executor,
            lambda: exchange.fetch_funding_rate("BTC/USDT:USDT")
        )
        rate = data.get("fundingRate", 0)
        log.info(f"Funding Rate BTC: {rate:.6f}")
        return rate
    except Exception as e:
        log.warning(f"Failed to fetch funding rate: {e}")
        return None


async def fetch_orderbook_summary(exchange, symbol: str = "BTC/USDT") -> dict | None:
    """Fetch L2 orderbook (top 20 levels) from Binance."""
    try:
        loop = asyncio.get_event_loop()

        # Resolve symbol for futures
        fetch_sym = symbol
        if symbol not in exchange.markets:
            fetch_sym = f"{symbol}:USDT"

        ob = await loop.run_in_executor(
            _executor,
            lambda: exchange.fetch_order_book(fetch_sym, limit=20)
        )

        bids = [{"price": b[0], "quantity": b[1]} for b in ob.get("bids", [])[:20]]
        asks = [{"price": a[0], "quantity": a[1]} for a in ob.get("asks", [])[:20]]

        spread = 0
        if bids and asks:
            best_bid = bids[0]["price"]
            best_ask = asks[0]["price"]
            mid = (best_bid + best_ask) / 2
            spread = (best_ask - best_bid) / mid * 100 if mid > 0 else 0

        log.info(f"Orderbook: {len(bids)} bids, {len(asks)} asks, spread: {spread:.4f}%")
        return {"bids": bids, "asks": asks, "spread_pct": spread}

    except Exception as e:
        log.warning(f"Failed to fetch orderbook: {e}")
        return None


async def fetch_news_sentiment() -> str:
    """
    Fetch a basic sentiment summary from crypto news.
    Uses CoinGecko global data as a proxy for market sentiment.
    """
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(COINGECKO_GLOBAL_URL)
            resp.raise_for_status()
            data = resp.json().get("data", {})

            btc_dom = data.get("market_cap_percentage", {}).get("btc", 0)
            market_cap_change = data.get("market_cap_change_percentage_24h_usd", 0)
            total_volume = data.get("total_volume", {}).get("usd", 0)

            summary = (
                f"BTC dominance: {btc_dom:.1f}%. "
                f"Total crypto market cap 24h change: {market_cap_change:.2f}%. "
                f"Total 24h volume: ${total_volume/1e9:.1f}B."
            )
            log.info(f"News sentiment: {summary}")
            return summary

    except Exception as e:
        log.warning(f"Failed to fetch news sentiment: {e}")
        return ""
