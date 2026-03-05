"""
MarketState: shared, thread-safe snapshot of current market conditions.

Updated by the webhook ingest layer; read by strategies, regime detector,
risk manager, and capital allocator.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Regime(str, Enum):
    TRENDING = "trending"
    RANGING = "ranging"
    HIGH_VOLATILITY = "high_volatility"
    ILLIQUID = "illiquid"
    UNKNOWN = "unknown"


@dataclass
class AlertPayload:
    """Normalised TradingView alert payload."""

    strategy: str
    symbol: str
    direction: str          # "long" | "short" | "flat"
    confidence: float       # 0.0–1.0
    stop: float
    target: float
    price: float
    atr: float
    timestamp: datetime
    raw: dict[str, Any] = field(default_factory=dict)

    # Optional regime indicators forwarded from Pine Script
    ema_fast: float | None = None
    ema_slow: float | None = None
    adx: float | None = None
    bb_width: float | None = None
    volume_ratio: float | None = None


@dataclass
class PortfolioState:
    """Live portfolio snapshot updated after every fill."""

    equity: float = 100_000.0
    cash: float = 100_000.0
    gross_long_exposure: float = 0.0
    gross_short_exposure: float = 0.0
    open_positions: dict[str, float] = field(default_factory=dict)  # symbol → notional
    daily_pnl: float = 0.0
    weekly_pnl: float = 0.0
    peak_equity: float = 100_000.0
    consecutive_losses: int = 0
    total_trades: int = 0

    @property
    def drawdown(self) -> float:
        if self.peak_equity == 0:
            return 0.0
        return (self.peak_equity - self.equity) / self.peak_equity

    @property
    def net_exposure(self) -> float:
        return self.gross_long_exposure - self.gross_short_exposure

    @property
    def total_exposure(self) -> float:
        return self.gross_long_exposure + self.gross_short_exposure

    def update_peak(self) -> None:
        if self.equity > self.peak_equity:
            self.peak_equity = self.equity


class MarketState:
    """
    Central shared state object.

    All mutations go through async-safe update methods so concurrent
    coroutines never see a partially-written state.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.latest_alert: AlertPayload | None = None
        self.alert_history: list[AlertPayload] = []
        self.regime: Regime = Regime.UNKNOWN
        self.portfolio: PortfolioState = PortfolioState()
        self.is_halted: bool = False
        self.halt_reason: str = ""

    async def update_alert(self, alert: AlertPayload) -> None:
        async with self._lock:
            self.latest_alert = alert
            self.alert_history.append(alert)
            # Keep last 500 alerts in memory
            if len(self.alert_history) > 500:
                self.alert_history = self.alert_history[-500:]

    async def update_regime(self, regime: Regime) -> None:
        async with self._lock:
            self.regime = regime

    async def update_portfolio(self, portfolio: PortfolioState) -> None:
        async with self._lock:
            self.portfolio = portfolio
            self.portfolio.update_peak()

    async def halt(self, reason: str) -> None:
        async with self._lock:
            self.is_halted = True
            self.halt_reason = reason

    async def resume(self) -> None:
        async with self._lock:
            self.is_halted = False
            self.halt_reason = ""

    def snapshot(self) -> dict[str, Any]:
        """Return a serialisable snapshot for logging/monitoring."""
        return {
            "regime": self.regime.value,
            "is_halted": self.is_halted,
            "halt_reason": self.halt_reason,
            "portfolio": {
                "equity": self.portfolio.equity,
                "daily_pnl": self.portfolio.daily_pnl,
                "weekly_pnl": self.portfolio.weekly_pnl,
                "drawdown": self.portfolio.drawdown,
                "net_exposure": self.portfolio.net_exposure,
                "total_exposure": self.portfolio.total_exposure,
                "consecutive_losses": self.portfolio.consecutive_losses,
            },
            "latest_alert": (
                {
                    "strategy": self.latest_alert.strategy,
                    "symbol": self.latest_alert.symbol,
                    "direction": self.latest_alert.direction,
                    "confidence": self.latest_alert.confidence,
                    "timestamp": self.latest_alert.timestamp.isoformat(),
                }
                if self.latest_alert
                else None
            ),
        }
