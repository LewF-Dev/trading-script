"""
Integration test: full alert → signal → execution pipeline in paper mode.

Uses the actual engine components wired together (no mocks) to verify
end-to-end behaviour.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from capital.allocator import CapitalAllocator
from conflict.resolver import ConflictResolver
from engine.failsafe import Failsafe
from engine.market_state import AlertPayload, MarketState, PortfolioState, Regime
from engine.run_loop import RunLoop
from execution.tradingview_adapter import TradingViewAdapter
from performance.explainer import TradeExplainer
from performance.metrics_monitor import MetricsMonitor
from performance.tracker import PerformanceTracker
from regime.detector import RegimeDetector
from risk.manager import RiskManager
from self_refine.optimizer import SelfRefinementModule
from strategies.trend_following import TrendFollowingStrategy


def _build_run_loop(tmp_path) -> tuple[RunLoop, MarketState]:
    ms = MarketState()
    ms.portfolio = PortfolioState(equity=100_000.0, cash=100_000.0, peak_equity=100_000.0)

    strategies = [TrendFollowingStrategy()]
    regime_detector = RegimeDetector({"confirmation_bars": 1})
    capital_allocator = CapitalAllocator()
    conflict_resolver = ConflictResolver()
    risk_manager = RiskManager()
    adapter = TradingViewAdapter({"mode": "paper"})
    tracker = PerformanceTracker(log_path=str(tmp_path / "trades.jsonl"))
    explainer = TradeExplainer(log_path=str(tmp_path / "explanations.jsonl"))
    metrics = MetricsMonitor()
    self_refine = SelfRefinementModule({"enabled": False})
    failsafe = Failsafe()

    run_loop = RunLoop(
        strategies=strategies,
        regime_detector=regime_detector,
        capital_allocator=capital_allocator,
        conflict_resolver=conflict_resolver,
        risk_manager=risk_manager,
        adapter=adapter,
        performance_tracker=tracker,
        explainer=explainer,
        metrics_monitor=metrics,
        self_refinement=self_refine,
        failsafe=failsafe,
    )
    return run_loop, ms


@pytest.mark.asyncio
async def test_full_pipeline_produces_fill(tmp_path):
    run_loop, ms = _build_run_loop(tmp_path)

    # price=100, stop=90 → per_unit_risk=$10
    # risk_unit=$500 (allocator cap) → position_size=50 units → notional=$5000 (5% equity, within 25% cap)
    alert = AlertPayload(
        strategy="trend_following",
        symbol="TESTUSDT",
        direction="long",
        confidence=0.75,
        stop=90.0,
        target=120.0,
        price=100.0,
        atr=5.0,
        timestamp=datetime.now(timezone.utc),
        ema_fast=98.0,
        ema_slow=92.0,
        adx=30.0,
        bb_width=0.04,
        volume_ratio=1.8,
    )

    await run_loop.process(alert, ms)

    # Verify trade was logged
    assert run_loop.performance_tracker.total_trades == 1


@pytest.mark.asyncio
async def test_halted_engine_skips_processing(tmp_path):
    run_loop, ms = _build_run_loop(tmp_path)
    await ms.halt("test halt")

    alert = AlertPayload(
        strategy="trend_following",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.75,
        stop=29500.0,
        target=31000.0,
        price=30000.0,
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
    )

    await run_loop.process(alert, ms)
    assert run_loop.performance_tracker.total_trades == 0


@pytest.mark.asyncio
async def test_low_confidence_no_fill(tmp_path):
    run_loop, ms = _build_run_loop(tmp_path)

    alert = AlertPayload(
        strategy="trend_following",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.30,  # below min_confidence=0.5
        stop=29500.0,
        target=31000.0,
        price=30000.0,
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
        adx=30.0,
    )

    await run_loop.process(alert, ms)
    assert run_loop.performance_tracker.total_trades == 0
