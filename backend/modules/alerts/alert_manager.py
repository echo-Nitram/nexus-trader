"""
Nexus AI Trader 2026 - Alert Manager (Section 3.7)
Multi-channel notification system: Telegram + Email + Webhook.

Alert levels and channels defined in Section 3.7 table.
"""

import asyncio
import smtplib
from email.mime.text import MIMEText
from datetime import datetime

from event_bus import EventBus, Event, EventChannel
from config import settings
from logger import get_logger

log = get_logger("alerts")


class AlertManager:
    """
    Multi-channel alert system.
    Subscribes to ALERT events and dispatches to configured channels.
    """

    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self._alert_history: list[dict] = []
        self._telegram_available = False
        self._email_available = False

        # Check available channels
        if settings.telegram_bot_token and not settings.telegram_bot_token.startswith("your_"):
            self._telegram_available = True
        if settings.smtp_user and not settings.smtp_user.startswith("your_"):
            self._email_available = True

        # Subscribe to alerts
        self.event_bus.subscribe(EventChannel.ALERT, self._on_alert)

        log.info(
            f"Alert Manager: Telegram={'ON' if self._telegram_available else 'OFF'} | "
            f"Email={'ON' if self._email_available else 'OFF'}"
        )

    async def _on_alert(self, event: Event):
        """Process incoming alert event."""
        data = event.data
        level = data.get("level", "info")
        message = data.get("message", "")
        source = event.source

        alert = {
            "level": level,
            "message": message,
            "source": source,
            "timestamp": datetime.utcnow().isoformat(),
        }
        self._alert_history.append(alert)

        # Keep only last 200 alerts in memory
        if len(self._alert_history) > 200:
            self._alert_history = self._alert_history[-200:]

        log.info(f"ALERT [{level.upper()}] from {source}: {message}")

        # Dispatch based on level
        if level in ("critical", "warning"):
            await self._send_telegram(f"[{level.upper()}] {message}")
            if level == "critical":
                await self._send_email(
                    subject=f"NEXUS CRITICAL: {message[:50]}",
                    body=f"Source: {source}\nTime: {alert['timestamp']}\n\n{message}",
                )
        elif level == "info":
            await self._send_telegram(message)

    async def _send_telegram(self, message: str):
        """Send message via Telegram bot."""
        if not self._telegram_available:
            return

        try:
            import telegram
            bot = telegram.Bot(token=settings.telegram_bot_token)
            await bot.send_message(
                chat_id=settings.telegram_chat_id,
                text=f"🤖 Nexus Trader\n{message}",
                parse_mode="HTML",
            )
            log.debug(f"Telegram sent: {message[:50]}...")
        except Exception as e:
            log.error(f"Telegram send failed: {e}")

    async def _send_email(self, subject: str, body: str):
        """Send email alert via SMTP."""
        if not self._email_available:
            return

        try:
            msg = MIMEText(body)
            msg["Subject"] = subject
            msg["From"] = settings.smtp_user
            msg["To"] = settings.alert_email_to

            # Run SMTP in thread to not block async loop
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._smtp_send, msg)
            log.debug(f"Email sent: {subject}")
        except Exception as e:
            log.error(f"Email send failed: {e}")

    def _smtp_send(self, msg: MIMEText):
        """Synchronous SMTP send (runs in executor)."""
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)

    def get_history(self, limit: int = 50) -> list[dict]:
        """Get recent alert history."""
        return self._alert_history[-limit:]

    def get_status(self) -> dict:
        return {
            "telegram_enabled": self._telegram_available,
            "email_enabled": self._email_available,
            "total_alerts": len(self._alert_history),
            "recent": self._alert_history[-5:],
        }
