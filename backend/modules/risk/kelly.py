"""
Nexus AI Trader 2026 - Kelly Criterion (Section 3.4.2)
Dynamic position sizing based on historical win rate and payoff ratio.
Formula: position_size = balance * kelly_fraction * (confidence/100) * risk_per_trade
Kelly fraction calculated over last 50 trades.
"""

from database import get_connection
from logger import get_logger

log = get_logger("risk.kelly")


def calc_kelly_fraction(max_fraction: float = 0.25) -> float:
    """
    Calculate Kelly fraction from last 50 completed trades.
    Kelly % = W - (1-W)/R
    Where W = win rate, R = avg_win / avg_loss ratio
    Capped at max_fraction for safety.
    """
    try:
        conn = get_connection()
        cursor = conn.execute(
            "SELECT pnl_pct FROM trades WHERE status='CLOSED' AND pnl_pct IS NOT NULL "
            "ORDER BY closed_at DESC LIMIT 50"
        )
        trades = [row[0] for row in cursor.fetchall()]
        conn.close()

        if len(trades) < 10:
            log.debug(f"Kelly: only {len(trades)} trades, using default {max_fraction}")
            return max_fraction

        winners = [t for t in trades if t > 0]
        losers = [t for t in trades if t < 0]

        if not losers:
            return max_fraction
        if not winners:
            return 0.05

        win_rate = len(winners) / len(trades)
        avg_win = sum(winners) / len(winners)
        avg_loss = abs(sum(losers) / len(losers))

        if avg_loss == 0:
            return max_fraction

        payoff_ratio = avg_win / avg_loss
        kelly = win_rate - (1 - win_rate) / payoff_ratio
        kelly = max(0.05, min(kelly, max_fraction))

        log.info(
            f"Kelly: WR={win_rate:.1%} R={payoff_ratio:.2f} "
            f"Raw={kelly:.3f} Capped={kelly:.3f} "
            f"({len(trades)} trades)"
        )
        return kelly

    except Exception as e:
        log.error(f"Kelly calculation failed: {e}")
        return max_fraction


def calc_position_size(
    balance: float,
    confidence: float,
    risk_per_trade: float,
    kelly_max: float = 0.25,
) -> float:
    """
    Calculate position size using modified Kelly Criterion.
    position_size = balance * kelly * (confidence/100) * risk_per_trade
    """
    kelly = calc_kelly_fraction(kelly_max)
    size = kelly * (confidence / 100) * risk_per_trade
    size = max(0.01, min(size, risk_per_trade))

    log.debug(f"Position size: kelly={kelly:.3f} conf={confidence:.0f}% risk={risk_per_trade:.3f} -> {size:.4f}")
    return size


def calculate_kelly() -> dict:
    """
    Full Kelly report for the API endpoint.
    Returns current Kelly fraction with all intermediate values.
    """
    try:
        conn = get_connection()
        cursor = conn.execute(
            "SELECT pnl_pct FROM trades WHERE status='CLOSED' AND pnl_pct IS NOT NULL "
            "ORDER BY closed_at DESC LIMIT 50"
        )
        trades = [row[0] for row in cursor.fetchall()]
        conn.close()

        if len(trades) < 2:
            return {
                "kelly_fraction": 0.25,
                "trades_analyzed": len(trades),
                "win_rate": 0,
                "avg_win": 0,
                "avg_loss": 0,
                "payoff_ratio": 0,
                "note": f"Need at least 10 trades, have {len(trades)}. Using default 0.25.",
            }

        winners = [t for t in trades if t > 0]
        losers = [t for t in trades if t < 0]

        win_rate = len(winners) / len(trades) if trades else 0
        avg_win = sum(winners) / len(winners) if winners else 0
        avg_loss = abs(sum(losers) / len(losers)) if losers else 0.001
        payoff_ratio = avg_win / avg_loss if avg_loss > 0 else 0

        if avg_loss > 0 and payoff_ratio > 0:
            raw_kelly = win_rate - (1 - win_rate) / payoff_ratio
        else:
            raw_kelly = 0.25

        capped = max(0.05, min(raw_kelly, 0.25))

        return {
            "kelly_fraction": round(capped, 4),
            "raw_kelly": round(raw_kelly, 4),
            "trades_analyzed": len(trades),
            "win_rate": round(win_rate * 100, 1),
            "avg_win_pct": round(avg_win, 2),
            "avg_loss_pct": round(avg_loss, 2),
            "payoff_ratio": round(payoff_ratio, 2),
        }

    except Exception as e:
        log.error(f"Kelly report failed: {e}")
        return {"kelly_fraction": 0.25, "error": str(e)}
