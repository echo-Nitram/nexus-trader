"""
Nexus AI Trader 2026 - Risk Profiles
Supports both swing trading (1h) and scalping (1m) modes.
User selects from the dashboard UI.
"""

from config import settings

# ============================================================
# Scalping Risk Profiles ($100 capital, 10x leverage, 1m candles)
# ============================================================
SCALPING_PROFILES = {
    "conservative": {
        "name": "Scalp Conservador",
        "description": "Scalping seguro. Pocas operaciones, alta selectividad.",
        "max_risk_per_trade": 0.015,       # 1.5% = $1.50 per trade
        "max_daily_drawdown": 0.03,        # 3% = $3 daily max loss
        "max_weekly_drawdown": 0.05,       # 5% = $5 weekly max loss
        "max_open_positions": 1,
        "consensus_threshold": 0.75,       # Need 75% consensus
        "position_size_multiplier": 0.7,
        "max_consecutive_losses": 3,
        "kelly_fraction": 0.15,
        "sl_pct": 0.10,                    # 0.10% stop loss
        "tp_pct": 0.20,                    # 0.20% take profit (1:2)
        "rsi_oversold": 20,                # Very oversold
        "rsi_overbought": 80,              # Very overbought
        "leverage": 10,
    },
    "moderate": {
        "name": "Scalp Moderado",
        "description": "Balance entre frecuencia y seguridad.",
        "max_risk_per_trade": 0.02,        # 2% = $2 per trade
        "max_daily_drawdown": 0.05,        # 5% = $5 daily max loss
        "max_weekly_drawdown": 0.08,       # 8% = $8 weekly max loss
        "max_open_positions": 1,
        "consensus_threshold": 0.70,       # Need 70% consensus
        "position_size_multiplier": 1.0,
        "max_consecutive_losses": 4,
        "kelly_fraction": 0.20,
        "sl_pct": 0.15,                    # 0.15% stop loss
        "tp_pct": 0.30,                    # 0.30% take profit (1:2)
        "rsi_oversold": 25,
        "rsi_overbought": 75,
        "leverage": 10,
    },
    "aggressive": {
        "name": "Scalp Agresivo",
        "description": "Maximo trades, menor selectividad. Mayor riesgo.",
        "max_risk_per_trade": 0.03,        # 3% = $3 per trade
        "max_daily_drawdown": 0.08,        # 8% = $8 daily max loss
        "max_weekly_drawdown": 0.12,       # 12% = $12 weekly max loss
        "max_open_positions": 2,
        "consensus_threshold": 0.60,       # Lower threshold = more trades
        "position_size_multiplier": 1.5,
        "max_consecutive_losses": 5,
        "kelly_fraction": 0.30,
        "sl_pct": 0.20,                    # 0.20% stop loss
        "tp_pct": 0.40,                    # 0.40% take profit (1:2)
        "rsi_oversold": 30,
        "rsi_overbought": 70,
        "leverage": 10,
    },
}

# ============================================================
# Swing Trading Risk Profiles ($10,000 capital, 1h candles)
# ============================================================
SWING_PROFILES = {
    "conservative": {
        "name": "Conservador",
        "description": "Minimo riesgo por trade. Ideal para preservar capital.",
        "max_risk_per_trade": 0.005,
        "max_daily_drawdown": 0.02,
        "max_weekly_drawdown": 0.03,
        "max_open_positions": 1,
        "consensus_threshold": 0.80,
        "position_size_multiplier": 0.5,
        "max_consecutive_losses": 2,
        "kelly_fraction": 0.15,
        "sl_atr_multiplier": 1.0,
        "tp_atr_multiplier": 2.0,
    },
    "moderate": {
        "name": "Moderado",
        "description": "Balance entre riesgo y retorno.",
        "max_risk_per_trade": 0.01,
        "max_daily_drawdown": 0.03,
        "max_weekly_drawdown": 0.05,
        "max_open_positions": 2,
        "consensus_threshold": 0.70,
        "position_size_multiplier": 1.0,
        "max_consecutive_losses": 3,
        "kelly_fraction": 0.25,
        "sl_atr_multiplier": 1.5,
        "tp_atr_multiplier": 3.0,
    },
    "aggressive": {
        "name": "Agresivo",
        "description": "Mayor exposicion para maximizar retornos.",
        "max_risk_per_trade": 0.02,
        "max_daily_drawdown": 0.05,
        "max_weekly_drawdown": 0.08,
        "max_open_positions": 3,
        "consensus_threshold": 0.60,
        "position_size_multiplier": 1.5,
        "max_consecutive_losses": 5,
        "kelly_fraction": 0.35,
        "sl_atr_multiplier": 2.0,
        "tp_atr_multiplier": 4.0,
    },
}

# Select active profile set based on mode
RISK_PROFILES = SCALPING_PROFILES if settings.scalping_mode else SWING_PROFILES
DEFAULT_PROFILE = "moderate"


def get_profile(name: str) -> dict:
    return RISK_PROFILES.get(name, RISK_PROFILES[DEFAULT_PROFILE])


def list_profiles() -> dict:
    mode = "scalping" if settings.scalping_mode else "swing"
    result = {}
    for name, p in RISK_PROFILES.items():
        result[name] = {
            "name": p["name"],
            "description": p["description"],
            "max_risk_per_trade": f"{p['max_risk_per_trade']:.1%}",
            "max_daily_drawdown": f"{p['max_daily_drawdown']:.0%}",
            "max_open_positions": p["max_open_positions"],
            "consensus_threshold": f"{p['consensus_threshold']:.0%}",
        }
        if "sl_pct" in p:
            result[name]["sl_pct"] = f"{p['sl_pct']:.2f}%"
            result[name]["tp_pct"] = f"{p['tp_pct']:.2f}%"
            result[name]["leverage"] = p.get("leverage", 1)
        elif "sl_atr_multiplier" in p:
            result[name]["sl_atr"] = f"{p['sl_atr_multiplier']}x"
            result[name]["tp_atr"] = f"{p['tp_atr_multiplier']}x"
    result["_mode"] = mode
    return result
