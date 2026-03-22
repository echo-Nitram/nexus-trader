-- ============================================================
-- Migration 001: trades table
-- Nexus AI Trader 2026 - Section 4.1
-- ============================================================

CREATE TABLE IF NOT EXISTS trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT NOT NULL,
    side            TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    entry_price     REAL NOT NULL,
    exit_price      REAL,
    quantity        REAL NOT NULL,
    stop_loss       REAL NOT NULL,
    take_profit     REAL,
    pnl_pct         REAL,
    pnl_usd         REAL,
    fees_usd        REAL,
    slippage_pct    REAL,
    confidence      INTEGER CHECK (confidence BETWEEN 0 AND 100),
    reasoning       TEXT,
    agent_votes     TEXT,  -- JSON
    provider_used   TEXT CHECK (provider_used IN ('claude', 'gemini', 'ollama')),
    status          TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED', 'CANCELLED')),
    opened_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    closed_at       TIMESTAMP,
    exchange_order_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status);
CREATE INDEX IF NOT EXISTS idx_trades_opened_at ON trades(opened_at);
