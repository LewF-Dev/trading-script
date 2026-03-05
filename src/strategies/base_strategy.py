"""
BaseStrategy: abstract contract for all trading strategies.

Each concrete strategy receives a MarketState snapshot and returns a
Signal (or None if conditions are not met). Strategies are stateless
with respect to execution; all shared state lives in MarketState.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from engine.market_state import MarketState, Regime


@dataclass
class Signal:
    """
    Actionable trading signal produced by a strategy.

    risk_unit is the dollar amount risked on this trade (used by the
    capital allocator to size positions).
    """

    strategy: str
    symbol: str
    direction: str          # "long" | "short" | "flat"
    confidence: float       # 0.0–1.0
    stop: float
    target: float
    price: float
    risk_unit: float        # $ at risk
    atr: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def risk_reward(self) -> float:
        """Reward-to-risk ratio (always positive)."""
        risk = abs(self.price - self.stop)
        reward = abs(self.target - self.price)
        return reward / risk if risk > 0 else 0.0

    @property
    def position_size(self) -> float:
        """Units to trade given risk_unit and per-unit risk."""
        per_unit_risk = abs(self.price - self.stop)
        return self.risk_unit / per_unit_risk if per_unit_risk > 0 else 0.0


class BaseStrategy(ABC):
    """
    Abstract base for all strategies.

    Subclasses implement generate_signal() and declare which regimes
    they are active in via active_regimes.
    """

    # Override in subclasses to restrict activation to specific regimes.
    active_regimes: set[Regime] = {
        Regime.TRENDING,
        Regime.RANGING,
        Regime.HIGH_VOLATILITY,
        Regime.ILLIQUID,
        Regime.UNKNOWN,
    }

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = config or {}
        self.enabled: bool = self.config.get("enabled", True)
        self.min_confidence: float = self.config.get("min_confidence", 0.5)
        self.consecutive_losses: int = 0
        self.expectancy: float = 0.0

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def is_active(self, regime: Regime) -> bool:
        """Strategy is active when enabled and the regime matches."""
        return self.enabled and regime in self.active_regimes

    def disable(self, reason: str = "") -> None:
        self.enabled = False

    def enable(self) -> None:
        self.enabled = True

    @abstractmethod
    def generate_signal(self, market_state: MarketState) -> Signal | None:
        """
        Produce a Signal from the current market state.

        Return None if no trade is warranted.
        """
        ...

    def update_performance(self, pnl: float) -> None:
        """
        Called by PerformanceTracker after each fill to update internal
        counters used for auto-disable logic.
        """
        if pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0

        # Rolling expectancy (simple EMA with α=0.1)
        self.expectancy = 0.9 * self.expectancy + 0.1 * pnl

        # Auto-disable on sustained underperformance
        max_losses = self.config.get("max_consecutive_losses", 10)
        min_expectancy = self.config.get("min_expectancy", -0.01)
        if self.consecutive_losses >= max_losses or self.expectancy < min_expectancy:
            self.disable(
                f"auto-disabled: consecutive_losses={self.consecutive_losses}, "
                f"expectancy={self.expectancy:.4f}"
            )
