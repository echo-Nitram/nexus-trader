"""
Nexus AI Trader 2026 - Health Monitor (Section 3.8)
Supervises all modules via heartbeats.
- If a module doesn't respond in 90s: auto-restart attempt
- If restart fails 3 times: pause trading + critical alert
- Exposes GET /health for external checks
"""

import asyncio
from datetime import datetime, timedelta

from event_bus import EventBus, Event, EventChannel
from models.events import HealthStatus, ModuleStatus
from logger import get_logger

log = get_logger("health")


class HealthMonitor:
    """
    Centralized health monitoring for all Nexus modules.
    Receives heartbeats via Event Bus and tracks module status.
    """

    # Thresholds
    HEARTBEAT_TIMEOUT_S = 90      # Module considered down after 90s silence
    MAX_RESTART_ATTEMPTS = 3       # Max auto-restart attempts before pause
    CHECK_INTERVAL_S = 15          # How often to check module health

    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self._module_status: dict[str, HealthStatus] = {}
        self._restart_counts: dict[str, int] = {}
        self._running = False
        self._started_at: datetime | None = None

        # Subscribe to heartbeats
        self.event_bus.subscribe(
            EventChannel.HEALTH_HEARTBEAT, self._on_heartbeat
        )

    async def _on_heartbeat(self, event: Event):
        """Process incoming heartbeat from a module."""
        status: HealthStatus = event.data
        self._module_status[status.module_name] = status

        # Reset restart counter on healthy heartbeat
        if status.status == ModuleStatus.HEALTHY:
            self._restart_counts[status.module_name] = 0

    async def start(self):
        """Start the health monitoring loop."""
        self._running = True
        self._started_at = datetime.utcnow()
        log.info("Health Monitor started")

        while self._running:
            await self._check_all_modules()
            await asyncio.sleep(self.CHECK_INTERVAL_S)

    async def stop(self):
        """Stop the health monitor."""
        self._running = False
        log.info("Health Monitor stopped")

    async def _check_all_modules(self):
        """Check all registered modules for timeout or degradation."""
        now = datetime.utcnow()

        for name, status in self._module_status.items():
            if status.last_heartbeat is None:
                continue

            elapsed = (now - status.last_heartbeat).total_seconds()

            if elapsed > self.HEARTBEAT_TIMEOUT_S:
                log.warning(
                    f"Module [{name}] heartbeat timeout "
                    f"({elapsed:.0f}s > {self.HEARTBEAT_TIMEOUT_S}s)"
                )
                await self._handle_module_down(name)

    async def _handle_module_down(self, module_name: str):
        """Handle a module that appears to be down."""
        attempts = self._restart_counts.get(module_name, 0)

        if attempts < self.MAX_RESTART_ATTEMPTS:
            self._restart_counts[module_name] = attempts + 1
            log.warning(
                f"Attempting restart of [{module_name}] "
                f"(attempt {attempts + 1}/{self.MAX_RESTART_ATTEMPTS})"
            )
            # Publish restart command
            await self.event_bus.publish(Event(
                channel=EventChannel.SYSTEM_COMMAND,
                data={"command": "restart", "target": module_name},
                source="health_monitor",
            ))
        else:
            log.critical(
                f"Module [{module_name}] failed {self.MAX_RESTART_ATTEMPTS} "
                f"restart attempts. Sending critical alert."
            )
            # Publish critical alert
            await self.event_bus.publish(Event(
                channel=EventChannel.ALERT,
                data={
                    "level": "critical",
                    "message": (
                        f"Module [{module_name}] is DOWN after "
                        f"{self.MAX_RESTART_ATTEMPTS} restart attempts. "
                        f"Trading should be paused."
                    ),
                },
                source="health_monitor",
            ))

    def get_system_health(self) -> dict:
        """
        Return full system health report.
        Used by the /health endpoint.
        """
        modules = {}
        overall = ModuleStatus.HEALTHY

        for name, status in self._module_status.items():
            modules[name] = {
                "status": status.status.value,
                "last_heartbeat": (
                    status.last_heartbeat.isoformat()
                    if status.last_heartbeat else None
                ),
                "uptime_seconds": status.uptime_seconds,
                "error": status.error_message,
            }
            # Overall is worst status
            if status.status == ModuleStatus.DOWN:
                overall = ModuleStatus.DOWN
            elif (
                status.status == ModuleStatus.DEGRADED
                and overall != ModuleStatus.DOWN
            ):
                overall = ModuleStatus.DEGRADED

        uptime = 0.0
        if self._started_at:
            uptime = (datetime.utcnow() - self._started_at).total_seconds()

        return {
            "status": overall.value,
            "uptime_seconds": uptime,
            "modules": modules,
            "event_bus_stats": self.event_bus.stats,
            "timestamp": datetime.utcnow().isoformat(),
        }
