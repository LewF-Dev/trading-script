"""
Entry point: wires all components together and starts the FastAPI webhook server.

Usage:
    python -m engine.main --config configs/paper.yml
    trading-engine --config configs/production.yml
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import structlog
import uvicorn
import yaml

from capital.allocator import CapitalAllocator
from conflict.resolver import ConflictResolver
from data.ingest import WebhookServer
from engine.failsafe import Failsafe, FailsafeConfig
from engine.market_state import MarketState, PortfolioState
from engine.run_loop import RunLoop
from engine.scheduler import Scheduler
from execution.tradingview_adapter import TradingViewAdapter
from performance.explainer import TradeExplainer
from performance.metrics_monitor import MetricsMonitor
from performance.tracker import PerformanceTracker
from regime.detector import RegimeDetector
from risk.manager import RiskManager
from self_refine.optimizer import SelfRefinementModule
from strategies.breakout import BreakoutStrategy
from strategies.mean_reversion import MeanReversionStrategy
from strategies.trend_following import TrendFollowingStrategy
from utils.logging import configure_logging

log = structlog.get_logger(__name__)


def load_config(path: str) -> dict:  # type: ignore[type-arg]
    with open(path) as f:
        return yaml.safe_load(f)


def build_engine(config: dict) -> tuple[RunLoop, MarketState, Scheduler]:  # type: ignore[type-arg]
    """Construct and wire all engine components from config."""

    market_state = MarketState()
    market_state.portfolio = PortfolioState(
        equity=config.get("initial_equity", 100_000.0),
        cash=config.get("initial_equity", 100_000.0),
        peak_equity=config.get("initial_equity", 100_000.0),
    )

    # Failsafe
    fs_cfg = FailsafeConfig()
    risk_cfg = config.get("risk", {})
    fs_cfg.max_daily_loss_pct = risk_cfg.get("max_daily_loss_pct", 0.02)
    fs_cfg.max_weekly_loss_pct = risk_cfg.get("max_weekly_loss_pct", 0.05)
    fs_cfg.max_single_trade_loss_pct = risk_cfg.get("max_single_trade_loss_pct", 0.005)
    fs_cfg.max_long_exposure_pct = risk_cfg.get("max_long_exposure_pct", 0.25)
    fs_cfg.max_short_exposure_pct = risk_cfg.get("max_short_exposure_pct", 0.25)
    failsafe = Failsafe(fs_cfg)

    # Strategies
    strat_cfgs = config.get("strategies", {})
    strategies = [
        TrendFollowingStrategy(strat_cfgs.get("trend_following", {})),
        MeanReversionStrategy(strat_cfgs.get("mean_reversion", {})),
        BreakoutStrategy(strat_cfgs.get("breakout", {})),
    ]

    # Core components
    regime_detector = RegimeDetector(config.get("regime", {}))
    capital_allocator = CapitalAllocator(config.get("allocation", {}))
    conflict_resolver = ConflictResolver()
    risk_manager = RiskManager(risk_cfg)
    adapter = TradingViewAdapter(config.get("execution", {}))
    performance_tracker = PerformanceTracker()
    explainer = TradeExplainer()
    metrics_monitor = MetricsMonitor()
    self_refinement = SelfRefinementModule(config.get("self_refine", {}))

    run_loop = RunLoop(
        strategies=strategies,
        regime_detector=regime_detector,
        capital_allocator=capital_allocator,
        conflict_resolver=conflict_resolver,
        risk_manager=risk_manager,
        adapter=adapter,
        performance_tracker=performance_tracker,
        explainer=explainer,
        metrics_monitor=metrics_monitor,
        self_refinement=self_refinement,
        failsafe=failsafe,
    )

    scheduler = Scheduler()
    return run_loop, market_state, scheduler


async def run(config_path: str) -> None:
    config = load_config(config_path)
    configure_logging(config.get("log_level", "INFO"))

    log.info("engine.starting", config=config_path)

    run_loop, market_state, scheduler = build_engine(config)
    scheduler.start(market_state, None)

    server_cfg = config.get("server", {})
    app = WebhookServer(run_loop=run_loop, market_state=market_state).app

    uv_config = uvicorn.Config(
        app,
        host=server_cfg.get("host", "0.0.0.0"),
        port=server_cfg.get("port", 8080),
        log_level="warning",  # structlog handles app-level logging
    )
    server = uvicorn.Server(uv_config)

    try:
        await server.serve()
    finally:
        await scheduler.stop()
        log.info("engine.stopped")


def main() -> None:
    parser = argparse.ArgumentParser(description="Adaptive Multi-Strategy Trading Engine")
    parser.add_argument("--config", default="configs/paper.yml", help="Path to config YAML")
    args = parser.parse_args()

    if not Path(args.config).exists():
        print(f"Config not found: {args.config}", file=sys.stderr)
        sys.exit(1)

    asyncio.run(run(args.config))


if __name__ == "__main__":
    main()
