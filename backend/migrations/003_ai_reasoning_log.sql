-- ============================================================
-- Migration 003: ai_reasoning_log table
-- Nexus AI Trader 2026 - Section 4.3
-- ============================================================

CREATE TABLE IF NOT EXISTS ai_reasoning_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt_hash     TEXT,
    response_json   TEXT,  -- JSON
    provider_used   TEXT CHECK (provider_used IN ('claude', 'gemini', 'ollama')),
    model_version   TEXT,
    agent_type      TEXT CHECK (agent_type IN (
                        'technical', 'sentiment', 'macro', 'consensus'
                    )),
    latency_ms      INTEGER,
    tokens_input    INTEGER,
    tokens_output   INTEGER,
    cost_usd        REAL,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ai_log_provider ON ai_reasoning_log(provider_used);
CREATE INDEX IF NOT EXISTS idx_ai_log_agent ON ai_reasoning_log(agent_type);
CREATE INDEX IF NOT EXISTS idx_ai_log_created ON ai_reasoning_log(created_at);
