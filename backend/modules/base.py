"""
Nexus AI Trader 2026 - Base Module
Abstract base class that all system modules inherit from.
Provides health check, heartbeat, and lifecycle management.
"""

import asyncio
from abc import ABC, abstractmethod
from datetime import datetime

from event_bus import EventBus, Event, EventChannel
from models.events import HealthStatus, ModuleStatus
from logger import get_logger


class BaseModule(ABC):
    """
    Abstract base for all Nexus modules.
    Every module must implement start(), stop(), and _run().
    Heartbeats are sent automatically.
    """

    def __init__(self, name: str, event_bus: EventBus):
        self.name = name
        self.event_bus = event_bus
        self.log = get_logger(name)
        self._running = False
        self._started_at: datetime | None = None
        self._last_heartbeat: datetime | None = None
        self._status = ModuleStatus.UNKNOWN
        self._error_message: str | None = None

    @abstractmethod
    async def _run(self):
        """Main module loop. Implemented by each module."""
        pass

    async def start(self):
        """Start the module and begin heartbeat."""
        self._running = True
        self._started_at = datetime.utcnow()
        self._status = ModuleStatus.HEALTHY
        self.log.info(f"Module [{self.name}] starting...")

        # Run module logic and heartbeat concurrently
        await asyncio.gather(
            self._run(),
            self._heartbeat_loop(),
        )

    async def stop(self):
        """Gracefully stop the module."""
        self._running = False
        self._status = ModuleStatus.DOWN
        self.log.info(f"Module [{self.name}] stopped")

    async def _heartbeat_loop(self):
        """Send periodic heartbeat events to the Health Monitor."""
        from config import settings

        while self._running:
            self._last_heartbeat = datetime.utcnow()
            status = self.get_health()
            await self.event_bus.publish(
                Event(
                    channel=EventChannel.HEALTH_HEARTBEAT,
                    data=status,
                    source=self.name,
                )
            )
            await asyncio.sleep(settings.heartbeat_interval)

    def get_health(self) -> HealthStatus:
        """Return current health status."""
        uptime = 0.0
        if self._started_at:
            uptime = (datetime.utcnow() - self._started_at).total_seconds()

        return HealthStatus(
            module_name=self.name,
            status=self._status,
            last_heartbeat=self._last_heartbeat,
            uptime_seconds=uptime,
            error_message=self._error_message,
        )

    def set_degraded(self, reason: str):
        """Mark module as degraded."""
        self._status = ModuleStatus.DEGRADED
        self._error_message = reason
        self.log.warning(f"Module [{self.name}] degraded: {reason}")

    def set_healthy(self):
        """Mark module as healthy."""
        self._status = ModuleStatus.HEALTHY
        self._error_message = None
