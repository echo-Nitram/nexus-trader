"""
Nexus AI Trader 2026 - Event Bus
asyncio.Queue-based message bus for decoupled module communication.
Each module publishes and subscribes to typed event channels.
"""

import asyncio
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Coroutine

from logger import get_logger

log = get_logger("event_bus")


class EventChannel(str, Enum):
    """Named channels for the Event Bus."""

    MARKET_SNAPSHOT = "market_snapshot"
    TRADE_SIGNAL = "trade_signal"
    APPROVED_ORDER = "approved_order"
    ORDER_RESULT = "order_result"
    RISK_EVENT = "risk_event"
    PORTFOLIO_UPDATE = "portfolio_update"
    HEALTH_HEARTBEAT = "health_heartbeat"
    ALERT = "alert"
    SYSTEM_COMMAND = "system_command"


class Event:
    """Wrapper for events flowing through the bus."""

    def __init__(self, channel: EventChannel, data: Any, source: str = "unknown"):
        self.channel = channel
        self.data = data
        self.source = source
        self.timestamp = datetime.utcnow()
        self.id = f"{channel.value}_{self.timestamp.timestamp()}"

    def __repr__(self):
        return f"Event({self.channel.value}, source={self.source}, ts={self.timestamp.isoformat()})"


# Type alias for subscriber callbacks
Subscriber = Callable[[Event], Coroutine[Any, Any, None]]


class EventBus:
    """
    Central message bus using asyncio.Queue.
    Modules publish events to channels, subscribers receive them asynchronously.
    """

    def __init__(self):
        self._subscribers: dict[EventChannel, list[Subscriber]] = {
            channel: [] for channel in EventChannel
        }
        self._queue: asyncio.Queue[Event] = asyncio.Queue()
        self._running = False
        self._stats: dict[str, int] = {"published": 0, "delivered": 0, "errors": 0}

    def subscribe(self, channel: EventChannel, callback: Subscriber):
        """Register a callback for a specific event channel."""
        self._subscribers[channel].append(callback)
        log.debug(f"Subscriber added to {channel.value}: {callback.__qualname__}")

    def unsubscribe(self, channel: EventChannel, callback: Subscriber):
        """Remove a callback from a channel."""
        if callback in self._subscribers[channel]:
            self._subscribers[channel].remove(callback)

    async def publish(self, event: Event):
        """Publish an event to the bus."""
        await self._queue.put(event)
        self._stats["published"] += 1
        log.debug(f"Published: {event}")

    async def _dispatch(self, event: Event):
        """Dispatch an event to all subscribers of its channel."""
        subscribers = self._subscribers.get(event.channel, [])
        for callback in subscribers:
            try:
                await callback(event)
                self._stats["delivered"] += 1
            except Exception as e:
                self._stats["errors"] += 1
                log.error(
                    f"Error in subscriber {callback.__qualname__} "
                    f"for {event.channel.value}: {e}",
                    exc_info=True,
                )

    async def start(self):
        """Start the event bus processing loop."""
        self._running = True
        log.info("Event Bus started")
        while self._running:
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                await self._dispatch(event)
                self._queue.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                log.error(f"Event Bus error: {e}", exc_info=True)

    async def stop(self):
        """Stop the event bus."""
        self._running = False
        log.info(f"Event Bus stopped. Stats: {self._stats}")

    @property
    def stats(self) -> dict:
        return self._stats.copy()
