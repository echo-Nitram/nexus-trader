-- ============================================================
-- Migration 002: risk_events table
-- Nexus AI Trader 2026 - Section 4.2
-- ============================================================

CREATE TABLE IF NOT EXISTS risk_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type          TEXT NOT NULL CHECK (event_type IN (
                            'REJECTION', 'PAUSE', 'DRAWDOWN_LIMIT',
                            'KILLSWITCH', 'INCOHERENCE', 'POSITION_REDUCED'
                        )),
    rule_triggered      TEXT NOT NULL,
    details             TEXT,  -- JSON
    balance_at_event    REAL,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_risk_events_type ON risk_events(event_type);
CREATE INDEX IF NOT EXISTS idx_risk_events_rule ON risk_events(rule_triggered);
CREATE INDEX IF NOT EXISTS idx_risk_events_created ON risk_events(created_at);
