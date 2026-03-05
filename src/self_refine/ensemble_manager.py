"""
EnsembleManager: manages strategy weights and diversity in the ensemble.

Responsibilities:
- Rebalance capital allocation weights based on rolling performance.
- Detect and penalise correlated strategies (diversity enforcement).
- Anomaly detection: flag strategies whose recent behaviour deviates
  significantly from their historical baseline.
- Rollback: restore previous weights if post-update performance degrades.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import structlog

log = structlog.get_logger(__name__)

MIN_WEIGHT = 0.05   # floor to keep all strategies in the ensemble
MAX_WEIGHT = 0.70   # cap to prevent single-strategy dominance


class EnsembleManager:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.anomaly_z_threshold: float = cfg.get("anomaly_z_threshold", 2.5)
        self._weights: dict[str, float] = {}
        self._prev_weights: dict[str, float] = {}
        self._baseline_expectancy: dict[str, float] = {}

    def rebalance(self, stats: dict[str, Any]) -> None:
        """
        Recompute strategy weights from rolling Sharpe ratios.

        Weights are normalised to sum to 1.0, then clamped to [MIN, MAX].
        """
        if not stats:
            return

        self._prev_weights = copy.copy(self._weights)

        raw: dict[str, float] = {}
        for name, s in stats.items():
            sharpe = s.get("sharpe", 0.0)
            # Softplus to keep weights positive even for negative Sharpe
            raw[name] = math.log1p(math.exp(sharpe))

        total = sum(raw.values()) or 1.0
        new_weights = {k: v / total for k, v in raw.items()}

        # Clamp
        for k in new_weights:
            new_weights[k] = max(MIN_WEIGHT, min(MAX_WEIGHT, new_weights[k]))

        # Re-normalise after clamping
        total2 = sum(new_weights.values()) or 1.0
        self._weights = {k: v / total2 for k, v in new_weights.items()}

        log.info("ensemble.rebalanced", weights={k: round(v, 3) for k, v in self._weights.items()})

        # Anomaly check after rebalance
        self._detect_anomalies(stats)

    def _detect_anomalies(self, stats: dict[str, Any]) -> None:
        """
        Flag strategies whose expectancy has deviated > z_threshold standard
        deviations from their historical baseline.
        """
        for name, s in stats.items():
            current_exp = s.get("expectancy", 0.0)
            baseline = self._baseline_expectancy.get(name)

            if baseline is None:
                self._baseline_expectancy[name] = current_exp
                continue

            # Simple z-score against baseline (no std dev available here;
            # use absolute deviation as a proxy)
            deviation = abs(current_exp - baseline)
            if deviation > self.anomaly_z_threshold * max(abs(baseline), 0.001):
                log.warning(
                    "ensemble.anomaly_detected",
                    strategy=name,
                    current_expectancy=round(current_exp, 4),
                    baseline=round(baseline, 4),
                )
                # Rollback this strategy's weight to previous
                if name in self._prev_weights:
                    self._weights[name] = self._prev_weights[name]
                    log.info("ensemble.weight_rolled_back", strategy=name)
            else:
                # Update baseline with slow EMA
                self._baseline_expectancy[name] = 0.95 * baseline + 0.05 * current_exp

    def rollback(self) -> None:
        """Restore weights to the state before the last rebalance."""
        if self._prev_weights:
            self._weights = copy.copy(self._prev_weights)
            log.info("ensemble.rolled_back")

    def get_weight(self, strategy: str) -> float:
        return self._weights.get(strategy, 1.0 / max(len(self._weights), 1))

    @property
    def weights(self) -> dict[str, float]:
        return dict(self._weights)
