"""
Scheduler: periodic background tasks (daily reset, health checks, DR drills).

Uses asyncio tasks rather than a heavy scheduler dependency.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timezone

import structlog

log = structlog.get_logger(__name__)


class Scheduler:
    def __init__(self) -> None:
        self._tasks: list[asyncio.Task] = []  # type: ignore[type-arg]

    def start(self, market_state: object, performance_tracker: object) -> None:
        self._tasks.append(asyncio.create_task(self._daily_reset(market_state, performance_tracker)))
        self._tasks.append(asyncio.create_task(self._health_ping()))

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _daily_reset(self, market_state: object, performance_tracker: object) -> None:
        """Reset daily PnL counters at midnight UTC."""
        while True:
            now = datetime.now(timezone.utc)
            midnight = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
            seconds_until_midnight = (midnight - now).total_seconds() % 86400
            await asyncio.sleep(seconds_until_midnight)

            # Reset daily counters
            if hasattr(market_state, "portfolio"):
                market_state.portfolio.daily_pnl = 0.0  # type: ignore[union-attr]
            if hasattr(performance_tracker, "reset_daily"):
                performance_tracker.reset_daily()  # type: ignore[union-attr]

            log.info("scheduler.daily_reset", ts=datetime.now(timezone.utc).isoformat())

    async def _health_ping(self) -> None:
        """Log a heartbeat every 60 s so monitoring can detect silent failures."""
        while True:
            await asyncio.sleep(60)
            log.info("scheduler.heartbeat", ts=datetime.now(timezone.utc).isoformat())
