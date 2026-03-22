"""
Nexus AI Trader 2026 - RAG Memory (Section 3.3.3) COMPLETE
Uses sentence-transformers for 384d embeddings.
Falls back to simple feature extraction if model not available.
"""

import json
import uuid
from datetime import datetime
from typing import Optional

import numpy as np
import lancedb
import pyarrow as pa

from config import DATA_DIR
from models.events import MarketSnapshot
from logger import get_logger

log = get_logger("brain.memory")

LANCE_DIR = str(DATA_DIR / "lancedb")
TABLE_NAME = "rag_memory"

# Try to load sentence-transformers for 384d embeddings
_model = None
VECTOR_DIM = 384  # sentence-transformers default

def _load_embedding_model():
    global _model, VECTOR_DIM
    if _model is not None:
        return _model
    try:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer("all-MiniLM-L6-v2")  # 384d output
        VECTOR_DIM = 384
        log.info("Loaded sentence-transformers model (384d embeddings)")
        return _model
    except Exception as e:
        log.warning(f"sentence-transformers not available, using simple embeddings: {e}")
        VECTOR_DIM = 64
        return None


class RAGMemory:
    def __init__(self):
        self.db: Optional[lancedb.DBConnection] = None
        self.table = None
        self._initialized = False
        self._model = _load_embedding_model()

    def _ensure_db(self):
        if self._initialized:
            return
        self.db = lancedb.connect(LANCE_DIR)
        existing = self.db.table_names()
        if TABLE_NAME in existing:
            self.table = self.db.open_table(TABLE_NAME)
            log.info(f"RAG memory loaded: {self.table.count_rows()} entries")
        else:
            self.table = None
            log.info("RAG memory table not yet created (will create on first insert)")
        self._initialized = True

    def _create_table(self, first_record: dict):
        self.table = self.db.create_table(TABLE_NAME, [first_record])
        log.info("RAG memory table created")

    def _snapshot_to_vector(self, snapshot: MarketSnapshot) -> list[float]:
        """Convert market snapshot to embedding vector."""
        if self._model:
            return self._semantic_embedding(snapshot)
        return self._simple_embedding(snapshot)

    def _semantic_embedding(self, snapshot: MarketSnapshot) -> list[float]:
        """Use sentence-transformers for rich 384d embeddings."""
        parts = []
        if snapshot.candles:
            c = snapshot.candles[-1]
            parts.append(f"BTC price {c.close:.0f} volume {c.volume:.0f}")
        ind = snapshot.indicators
        if ind.rsi_14 is not None:
            zone = "oversold" if ind.rsi_14 < 30 else "overbought" if ind.rsi_14 > 70 else "neutral"
            parts.append(f"RSI {ind.rsi_14:.1f} {zone}")
        if ind.macd_histogram is not None:
            trend = "bullish" if ind.macd_histogram > 0 else "bearish"
            parts.append(f"MACD {trend} histogram {ind.macd_histogram:.2f}")
        if ind.atr_14 is not None:
            parts.append(f"ATR {ind.atr_14:.0f}")
        if snapshot.fear_greed_index is not None:
            fg = snapshot.fear_greed_index
            mood = "extreme fear" if fg < 25 else "fear" if fg < 40 else "neutral" if fg < 60 else "greed" if fg < 75 else "extreme greed"
            parts.append(f"Fear Greed {fg} {mood}")
        if snapshot.funding_rate is not None:
            parts.append(f"funding rate {snapshot.funding_rate:.6f}")

        text = ". ".join(parts) if parts else "neutral market conditions"
        embedding = self._model.encode(text).tolist()
        return embedding

    def _simple_embedding(self, snapshot: MarketSnapshot) -> list[float]:
        """Simple feature extraction (64d fallback)."""
        features = []
        if snapshot.candles:
            closes = [c.close for c in snapshot.candles[-10:]]
            if len(closes) >= 2:
                returns = [(closes[i]-closes[i-1])/closes[i-1] for i in range(1, len(closes))]
                features.extend(returns)
                features.append(np.std(returns) if len(returns) > 1 else 0.0)
                features.append(np.mean(returns))
            volumes = [c.volume for c in snapshot.candles[-10:]]
            if volumes:
                avg_vol = np.mean(volumes)
                if avg_vol > 0:
                    features.extend([v/avg_vol for v in volumes[-5:]])
        ind = snapshot.indicators
        if ind.rsi_14 is not None: features.append(ind.rsi_14 / 100.0)
        if ind.atr_14 is not None:
            cp = snapshot.candles[-1].close if snapshot.candles else 1
            features.append(ind.atr_14 / cp if cp > 0 else 0)
        if ind.macd_histogram is not None: features.append(ind.macd_histogram)
        if snapshot.fear_greed_index is not None: features.append(snapshot.fear_greed_index / 100.0)
        if snapshot.funding_rate is not None: features.append(snapshot.funding_rate * 1000)

        dim = 64
        if len(features) < dim:
            features.extend([0.0] * (dim - len(features)))
        return [float(f) for f in features[:dim]]

    async def store_trade(self, snapshot: MarketSnapshot, action: str, result_pnl_pct: float, reasoning: str, provider: str):
        self._ensure_db()
        vector = self._snapshot_to_vector(snapshot)
        record = {
            "id": str(uuid.uuid4()),
            "vector": vector,
            "symbol": snapshot.symbol,
            "market_snapshot": json.dumps({
                "rsi": snapshot.indicators.rsi_14, "atr": snapshot.indicators.atr_14,
                "fear_greed": snapshot.fear_greed_index, "funding_rate": snapshot.funding_rate,
                "price": snapshot.candles[-1].close if snapshot.candles else 0,
            }),
            "action_taken": action,
            "result_pnl_pct": result_pnl_pct,
            "reasoning": reasoning[:500],
            "provider_used": provider,
            "created_at": datetime.utcnow().isoformat(),
        }
        if self.table is None:
            self._create_table(record)
        else:
            self.table.add([record])
        log.info(f"RAG: Stored trade {action} | PnL: {result_pnl_pct:.2f}% | Total: {self.table.count_rows()}")

    async def search_similar(self, snapshot: MarketSnapshot, top_k: int = 3) -> list[dict]:
        self._ensure_db()
        if self.table is None or self.table.count_rows() == 0:
            return []
        vector = self._snapshot_to_vector(snapshot)
        try:
            results = self.table.search(vector).metric("cosine").limit(top_k).to_list()
            trades = [{
                "action_taken": r.get("action_taken", "HOLD"),
                "result_pnl_pct": r.get("result_pnl_pct", 0.0),
                "reasoning": r.get("reasoning", ""),
                "provider_used": r.get("provider_used", ""),
                "distance": r.get("_distance", 0.0),
            } for r in results]
            log.info(f"RAG: Found {len(trades)} similar trades")
            return trades
        except Exception as e:
            log.error(f"RAG search failed: {e}")
            return []

    def get_stats(self) -> dict:
        self._ensure_db()
        return {
            "total_entries": self.table.count_rows() if self.table else 0,
            "vector_dim": VECTOR_DIM,
            "model": "sentence-transformers/all-MiniLM-L6-v2" if self._model else "simple_features",
            "table": TABLE_NAME,
        }
