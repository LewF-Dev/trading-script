"""
RunLoop: the main per-alert processing pipeline.

Orchestrates: regime detection → strategy signal generation → capital
allocation → conflict resolution → risk checks → execution → logging →
self-refinement → failsafe.
"""

from __future__ import annotations

import time as _time
from typing import TYPE_CHECKING

import structlog

from engine.market_state import AlertPayload, MarketState
from engine.failsafe import Failsafe

if TYPE_CHECKING:
    from capital.allocator import CapitalAllocator
    from conflict.resolver import ConflictResolver
    from execution.tradingview_adapter import TradingViewAdapter
    from performance.explainer import TradeExplainer
    from performance.metrics_monitor import MetricsMonitor
    from performance.tracker import PerformanceTracker
    from regime.detector import RegimeDetector
    from risk.manager import RiskManager
    from self_refine.optimizer import SelfRefinementModule
    from strategies.base_strategy import BaseStrategy

log = structlog.get_logger(__name__)


class RunLoop:
    """
    Processes a single alert through the full pipeline.

    Designed to be called from the webhook handler; each invocation is
    independent and async-safe.
    """

    def __init__(
        self,
        strategies: list["BaseStrategy"],
        regime_detector: "RegimeDetector",
        capital_allocator: "CapitalAllocator",
        conflict_resolver: "ConflictResolver",
        risk_manager: "RiskManager",
        adapter: "TradingViewAdapter",
        performance_tracker: "PerformanceTracker",
        explainer: "TradeExplainer",
        metrics_monitor: "MetricsMonitor",
        self_refinement: "SelfRefinementModule",
        failsafe: Failsafe,
    ) -> None:
        self.strategies = strategies
        self.regime_detector = regime_detector
        self.capital_allocator = capital_allocator
        self.conflict_resolver = conflict_resolver
        self.risk_manager = risk_manager
        self.adapter = adapter
        self.performance_tracker = performance_tracker
        self.explainer = explainer
        self.metrics_monitor = metrics_monitor
        self.self_refinement = self_refinement
        self.failsafe = failsafe

    async def process(self, alert: AlertPayload, market_state: MarketState) -> None:
        t0 = _time.monotonic()

        # 1. Failsafe gate
        if not await self.failsafe.check(market_state):
            log.warning("run_loop.halted", reason=market_state.halt_reason)
            return

        # 2. Update shared state with the incoming alert
        await market_state.update_alert(alert)

        # 3. Detect market regime
        regime = self.regime_detector.detect(market_state)
        await market_state.update_regime(regime)

        # 4. Generate signals from active strategies
        active = [s for s in self.strategies if s.is_active(regime)]
        signals = []
        for strategy in active:
            sig = strategy.generate_signal(market_state)
            if sig is not None:
                signals.append(sig)

        if not signals:
            log.debug("run_loop.no_signals", regime=regime.value)
            self.metrics_monitor.record_cycle(latency=_time.monotonic() - t0, signals=0)
            return

        # 5. Capital allocation
        allocated = self.capital_allocator.allocate(signals, market_state.portfolio)

        # 6. Conflict resolution → single actionable signal
        final_signal = self.conflict_resolver.resolve(allocated)
        if final_signal is None:
            log.debug("run_loop.conflict_resolved_empty")
            self.metrics_monitor.record_cycle(latency=_time.monotonic() - t0, signals=len(signals))
            return

        # 7. Pre-trade risk check
        if not self.risk_manager.pre_trade_check(final_signal, market_state.portfolio):
            log.info("run_loop.risk_rejected", signal=final_signal.strategy)
            self.metrics_monitor.record_cycle(latency=_time.monotonic() - t0, signals=len(signals))
            return

        # 8. Execute
        fill = await self.adapter.execute(final_signal, market_state)

        # 9. Post-trade bookkeeping
        if fill:
            self.performance_tracker.log_trade(final_signal, fill)
            self.explainer.log(final_signal, fill, regime, market_state)
            await market_state.update_portfolio(market_state.portfolio)

        # 10. Self-refinement (non-blocking; runs in background)
        self.self_refinement.maybe_optimize(self.performance_tracker)

        # 11. Metrics
        latency = _time.monotonic() - t0
        self.metrics_monitor.record_cycle(latency=latency, signals=len(signals))
        log.info(
            "run_loop.cycle_complete",
            latency_ms=round(latency * 1000, 2),
            regime=regime.value,
            signals=len(signals),
            executed=fill is not None,
        )
