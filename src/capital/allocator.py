"""
CapitalAllocator: scales signal risk_units based on allocation mode.

Modes:
  equal       — each active strategy gets an equal share of the risk budget
  performance — weight by rolling Sharpe / expectancy (higher = more capital)
  regime      — fixed weights per regime type

The allocator does not change signal direction or stops; it only adjusts
risk_unit, which downstream position sizing uses to compute trade size.
"""

from __future__ import annotations

from typing import Any

import structlog

from engine.market_state import PortfolioState
from strategies.base_strategy import Signal

log = structlog.get_logger(__name__)

ALLOCATION_MODES = ("equal", "performance", "regime")


class CapitalAllocator:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.mode: str = cfg.get("mode", "equal")
        self.max_risk_per_trade_pct: float = cfg.get("max_risk_per_trade_pct", 0.005)
        self.total_risk_budget_pct: float = cfg.get("total_risk_budget_pct", 0.02)
        # Performance weights: strategy_name → weight (updated by SelfRefinementModule)
        self._performance_weights: dict[str, float] = {}

    def allocate(self, signals: list[Signal], portfolio: PortfolioState) -> list[Signal]:
        """
        Returns a new list of signals with adjusted risk_units.

        Signals that would exceed the per-trade cap are clamped.
        """
        if not signals:
            return []

        equity = portfolio.equity
        total_budget = equity * self.total_risk_budget_pct
        per_trade_cap = equity * self.max_risk_per_trade_pct

        if self.mode == "equal":
            share = min(total_budget / len(signals), per_trade_cap)
            return [self._scale(s, share) for s in signals]

        if self.mode == "performance":
            return self._performance_allocate(signals, total_budget, per_trade_cap)

        if self.mode == "regime":
            # Regime-based: same as equal for now; extend with regime-specific budgets
            share = min(total_budget / len(signals), per_trade_cap)
            return [self._scale(s, share) for s in signals]

        log.warning("allocator.unknown_mode", mode=self.mode)
        return signals

    def _performance_allocate(
        self, signals: list[Signal], total_budget: float, per_trade_cap: float
    ) -> list[Signal]:
        weights = []
        for s in signals:
            w = self._performance_weights.get(s.strategy, 1.0)
            weights.append(max(w, 0.01))  # floor to avoid zero allocation

        total_weight = sum(weights)
        result = []
        for s, w in zip(signals, weights):
            share = min((w / total_weight) * total_budget, per_trade_cap)
            result.append(self._scale(s, share))
        return result

    def update_performance_weight(self, strategy: str, weight: float) -> None:
        self._performance_weights[strategy] = max(weight, 0.0)

    @staticmethod
    def _scale(signal: Signal, risk_unit: float) -> Signal:
        """Return a copy of the signal with updated risk_unit."""
        from dataclasses import replace
        return replace(signal, risk_unit=risk_unit)
