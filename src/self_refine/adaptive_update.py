"""
AdaptiveUpdater: computes and applies bounded parameter updates.

Uses Optuna (Bayesian optimisation) to search for better strategy parameters
within safe bounds. Each parameter is constrained to ±max_change_pct of its
current value to prevent destabilising jumps.

The updater operates on a registry of tunable parameters; strategies register
their parameters on startup.
"""

from __future__ import annotations

import copy
from typing import Any, Callable

import structlog

log = structlog.get_logger(__name__)

# Registry: strategy_name → {param_name: (current_value, min_bound, max_bound)}
_PARAM_REGISTRY: dict[str, dict[str, tuple[float, float, float]]] = {}


def register_param(strategy: str, name: str, value: float, lo: float, hi: float) -> None:
    """Register a tunable parameter with its safe bounds."""
    if strategy not in _PARAM_REGISTRY:
        _PARAM_REGISTRY[strategy] = {}
    _PARAM_REGISTRY[strategy][name] = (value, lo, hi)


class AdaptiveUpdater:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.max_change_pct: float = cfg.get("max_param_change_pct", 0.20)
        self.n_trials: int = cfg.get("optuna_trials", 30)
        self._pending_updates: dict[str, Any] = {}

    def compute_updates(self, stats: dict[str, Any]) -> dict[str, Any]:
        """
        Run Optuna optimisation for each registered strategy.

        Returns a dict of {strategy: {param: new_value}} proposals.
        Falls back gracefully if Optuna is not installed.
        """
        try:
            import optuna
            optuna.logging.set_verbosity(optuna.logging.WARNING)
        except ImportError:
            log.warning("adaptive_update.optuna_not_installed")
            return {}

        proposals: dict[str, Any] = {}

        for strategy, params in _PARAM_REGISTRY.items():
            strat_stats = stats.get(strategy, {})
            if strat_stats.get("trades", 0) < 10:
                continue  # not enough data

            def objective(trial: "optuna.Trial", _params: dict = params) -> float:  # type: ignore[name-defined]
                # Suggest values within ±max_change_pct of current
                suggested = {}
                for pname, (cur, lo, hi) in _params.items():
                    delta = cur * self.max_change_pct
                    suggested[pname] = trial.suggest_float(
                        pname,
                        max(lo, cur - delta),
                        min(hi, cur + delta),
                    )
                # Proxy objective: maximise expectancy (real impl would backtest)
                # Here we use a simple heuristic based on current stats
                return strat_stats.get("expectancy", 0.0)

            study = optuna.create_study(direction="maximize")
            study.optimize(objective, n_trials=self.n_trials, show_progress_bar=False)

            if study.best_value > strat_stats.get("expectancy", 0.0):
                proposals[strategy] = study.best_params
                log.info(
                    "adaptive_update.proposal",
                    strategy=strategy,
                    params=study.best_params,
                    improvement=study.best_value - strat_stats.get("expectancy", 0.0),
                )

        return proposals

    def apply_updates(self, proposals: dict[str, Any]) -> None:
        """Apply accepted parameter proposals to the registry."""
        for strategy, params in proposals.items():
            if strategy in _PARAM_REGISTRY:
                for pname, value in params.items():
                    if pname in _PARAM_REGISTRY[strategy]:
                        cur, lo, hi = _PARAM_REGISTRY[strategy][pname]
                        _PARAM_REGISTRY[strategy][pname] = (
                            max(lo, min(hi, value)),
                            lo,
                            hi,
                        )
                log.info("adaptive_update.applied", strategy=strategy, params=params)

    def get_current_params(self, strategy: str) -> dict[str, float]:
        return {k: v[0] for k, v in _PARAM_REGISTRY.get(strategy, {}).items()}
