"""
Nexus AI Trader 2026 - Global Configuration
Loads environment variables and exposes typed settings via Pydantic.
Supports scalping mode with 1m candles and leverage.
"""

from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
MIGRATIONS_DIR = Path(__file__).parent / "migrations"
PROMPTS_DIR = Path(__file__).parent / "prompts"


class Settings(BaseSettings):
    # --- Binance ---
    binance_api_key: str = ""
    binance_api_secret: str = ""
    binance_testnet: bool = True

    # --- Anthropic (Claude) ---
    anthropic_api_key: str = ""

    # --- Google (Gemini) ---
    google_api_key: str = ""

    # --- Telegram ---
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # --- Email ---
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    alert_email_to: str = ""

    # --- System ---
    log_level: str = "INFO"
    trading_enabled: bool = True
    paper_trading: bool = True
    default_provider: str = "claude"
    default_symbol: str = "BTC/USDT"

    # --- Risk Parameters ---
    max_risk_per_trade: float = Field(default=0.01, le=0.05)
    max_daily_drawdown: float = Field(default=0.03, le=0.10)
    max_weekly_drawdown: float = Field(default=0.05, le=0.15)
    max_open_positions: int = Field(default=2, le=5)

    # --- Scalping Mode ---
    scalping_mode: bool = True
    scalping_timeframe: str = "1m"          # 1m candles for scalping
    scalping_poll_interval: int = 5         # Check every 5 seconds
    scalping_leverage: int = 10             # 10x leverage
    scalping_starting_balance: float = 100.0  # $100 starting capital
    scalping_sl_pct: float = 0.15           # 0.15% stop loss
    scalping_tp_pct: float = 0.30           # 0.30% take profit
    scalping_rsi_oversold: int = 25         # RSI < 25 = BUY
    scalping_rsi_overbought: int = 75       # RSI > 75 = SELL
    scalping_position_monitor_interval: int = 5  # Check SL/TP every 5s

    # --- Health Monitor ---
    heartbeat_interval: int = 30
    health_check_port: int = 8000

    model_config = {
        "env_file": str(PROJECT_ROOT / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()


def ensure_directories():
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "logs").mkdir(exist_ok=True)
    (DATA_DIR / "lancedb").mkdir(exist_ok=True)
