-- ============================================================
-- Migration 004: portfolio_snapshots table
-- Nexus AI Trader 2026 - Section 4.4
-- ============================================================

CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    balance_usdt    REAL,
    unrealized_pnl  REAL,
    open_positions  INTEGER,
    daily_pnl_pct   REAL,
    weekly_pnl_pct  REAL,
    snapshot_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_snapshots_at ON portfolio_snapshots(snapshot_at);
