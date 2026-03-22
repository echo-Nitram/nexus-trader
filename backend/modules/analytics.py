"""
Nexus AI Trader 2026 - DuckDB Analytics (Section 4)
OLAP queries over historical data for advanced analytics.
"""

import duckdb

from config import DATA_DIR
from logger import get_logger

log = get_logger("analytics")

SQLITE_PATH = str(DATA_DIR / "nexus.db")


def get_duckdb():
    """Get DuckDB connection with SQLite attached."""
    conn = duckdb.connect()
    conn.execute(f"ATTACH '{SQLITE_PATH}' AS nexus (TYPE sqlite, READ_ONLY)")
    return conn


def trade_performance_by_provider() -> list[dict]:
    """Compare performance across AI providers."""
    try:
        conn = get_duckdb()
        result = conn.execute("""
            SELECT
                provider_used,
                COUNT(*) as total_trades,
                SUM(CASE WHEN pnl_pct > 0 THEN 1 ELSE 0 END) as winners,
                ROUND(AVG(pnl_pct), 2) as avg_pnl,
                ROUND(SUM(CASE WHEN pnl_pct > 0 THEN pnl_pct ELSE 0 END), 2) as gross_profit,
                ROUND(SUM(CASE WHEN pnl_pct < 0 THEN ABS(pnl_pct) ELSE 0 END), 2) as gross_loss,
                ROUND(SUM(fees_usd), 4) as total_fees
            FROM nexus.trades
            WHERE status = 'CLOSED' AND pnl_pct IS NOT NULL
            GROUP BY provider_used
            ORDER BY avg_pnl DESC
        """).fetchall()
        columns = ["provider", "total_trades", "winners", "avg_pnl", "gross_profit", "gross_loss", "total_fees"]
        conn.close()
        return [dict(zip(columns, row)) for row in result]
    except Exception as e:
        log.error(f"DuckDB query failed: {e}")
        return []


def daily_pnl_summary(days: int = 30) -> list[dict]:
    """Daily PnL summary for the last N days."""
    try:
        conn = get_duckdb()
        result = conn.execute(f"""
            SELECT
                DATE(opened_at) as date,
                COUNT(*) as trades,
                ROUND(SUM(pnl_pct), 2) as total_pnl,
                SUM(CASE WHEN pnl_pct > 0 THEN 1 ELSE 0 END) as winners
            FROM nexus.trades
            WHERE pnl_pct IS NOT NULL
                AND opened_at >= CURRENT_DATE - INTERVAL '{days} days'
            GROUP BY DATE(opened_at)
            ORDER BY date DESC
        """).fetchall()
        columns = ["date", "trades", "total_pnl", "winners"]
        conn.close()
        return [dict(zip(columns, row)) for row in result]
    except Exception as e:
        log.error(f"DuckDB query failed: {e}")
        return []


def risk_events_summary() -> list[dict]:
    """Summary of risk events by rule."""
    try:
        conn = get_duckdb()
        result = conn.execute("""
            SELECT
                rule_triggered,
                event_type,
                COUNT(*) as count,
                MIN(created_at) as first_occurrence,
                MAX(created_at) as last_occurrence
            FROM nexus.risk_events
            GROUP BY rule_triggered, event_type
            ORDER BY count DESC
        """).fetchall()
        columns = ["rule", "event_type", "count", "first", "last"]
        conn.close()
        return [dict(zip(columns, row)) for row in result]
    except Exception as e:
        log.error(f"DuckDB query failed: {e}")
        return []


def ai_cost_summary() -> list[dict]:
    """AI API cost breakdown by provider and agent."""
    try:
        conn = get_duckdb()
        result = conn.execute("""
            SELECT
                provider_used,
                agent_type,
                COUNT(*) as calls,
                ROUND(SUM(cost_usd), 4) as total_cost,
                ROUND(AVG(latency_ms), 0) as avg_latency,
                SUM(tokens_input) as total_tokens_in,
                SUM(tokens_output) as total_tokens_out
            FROM nexus.ai_reasoning_log
            GROUP BY provider_used, agent_type
            ORDER BY total_cost DESC
        """).fetchall()
        columns = ["provider", "agent", "calls", "total_cost", "avg_latency", "tokens_in", "tokens_out"]
        conn.close()
        return [dict(zip(columns, row)) for row in result]
    except Exception as e:
        log.error(f"DuckDB query failed: {e}")
        return []
