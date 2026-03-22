"""
Nexus AI Trader 2026 - Structured Logging
JSON-formatted logging with daily rotation and 30-day retention.
"""

import logging
import sys
from logging.handlers import TimedRotatingFileHandler
from pythonjsonlogger import json as json_logger

from config import DATA_DIR, settings


def setup_logging() -> logging.Logger:
    """Configure structured JSON logging for the application."""

    log_dir = DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # JSON formatter
    formatter = json_logger.JsonFormatter(
        fmt="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    # --- Main application log ---
    main_handler = TimedRotatingFileHandler(
        filename=log_dir / "nexus.log",
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    main_handler.setFormatter(formatter)

    # --- AI reasoning log (separate) ---
    ai_handler = TimedRotatingFileHandler(
        filename=log_dir / "ai_reasoning.log",
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    ai_handler.setFormatter(formatter)

    # --- Console handler (human readable for development) ---
    console_handler = logging.StreamHandler(sys.stdout)
    console_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
        datefmt="%H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)

    # Root logger
    root_logger = logging.getLogger("nexus")
    root_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    root_logger.addHandler(main_handler)
    root_logger.addHandler(console_handler)

    # AI-specific logger
    ai_logger = logging.getLogger("nexus.ai")
    ai_logger.addHandler(ai_handler)

    # Provider switch logger
    provider_handler = TimedRotatingFileHandler(
        filename=log_dir / "provider_switches.log",
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    provider_handler.setFormatter(formatter)
    provider_logger = logging.getLogger("nexus.provider")
    provider_logger.addHandler(provider_handler)

    root_logger.info("Logging initialized", extra={"log_level": settings.log_level})
    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Get a child logger under the nexus namespace."""
    return logging.getLogger(f"nexus.{name}")
