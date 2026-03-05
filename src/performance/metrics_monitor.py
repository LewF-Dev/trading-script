"""
MetricsMonitor: Prometheus metrics for latency, throughput, and signal quality.

Exposes metrics consumed by the /metrics endpoint (mounted in ingest.py).
Also provides in-process alerting hooks for threshold breaches.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Callable

import structlog
from prometheus_client import Counter, Gauge, Histogram, Summary

log = structlog.get_logger(__name__)

# Prometheus instruments
CYCLE_LATENCY = Histogram(
    "engine_cycle_latency_seconds",
    "Time to process one alert through the full pipeline",
    buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0],
)
SIGNALS_PER_CYCLE = Histogram(
    "engine_signals_per_cycle",
    "Number of signals generated per alert cycle",
    buckets=[0, 1, 2, 3, 5],
)
FILLS_TOTAL = Counter("engine_fills_total", "Total confirmed fills", ["mode"])
SLIPPAGE_TOTAL = Counter("engine_slippage_usd_total", "Cumulative slippage in USD")
DAILY_PNL = Gauge("engine_daily_pnl_usd", "Current day PnL in USD")
PORTFOLIO_EQUITY = Gauge("engine_portfolio_equity_usd", "Current portfolio equity")
DRAWDOWN = Gauge("engine_drawdown_pct", "Current drawdown as a fraction")
REGIME_GAUGE = Gauge("engine_regime", "Current market regime (encoded)", ["regime"])
ALERT_LATENCY = Summary("engine_alert_latency_seconds", "Latency from alert timestamp to processing")


class MetricsMonitor:
    """
    Records per-cycle metrics and fires alert callbacks on threshold breaches.
    """

    def __init__(self) -> None:
        self._latency_window: deque[float] = deque(maxlen=100)
        self._alert_callbacks: list[Callable[[str, float], None]] = []
        self._latency_alert_threshold: float = 1.0  # seconds

    def record_cycle(self, latency: float, signals: int) -> None:
        CYCLE_LATENCY.observe(latency)
        SIGNALS_PER_CYCLE.observe(signals)
        self._latency_window.append(latency)

        if latency > self._latency_alert_threshold:
            log.warning("metrics.high_latency", latency_s=round(latency, 3))
            self._fire_alert("high_latency", latency)

    def record_fill(self, mode: str, slippage: float) -> None:
        FILLS_TOTAL.labels(mode=mode).inc()
        SLIPPAGE_TOTAL.inc(slippage)

    def update_portfolio(self, equity: float, daily_pnl: float, drawdown: float) -> None:
        PORTFOLIO_EQUITY.set(equity)
        DAILY_PNL.set(daily_pnl)
        DRAWDOWN.set(drawdown)

    def update_regime(self, regime: str) -> None:
        # Reset all regime gauges then set the active one
        for r in ("trending", "ranging", "high_volatility", "illiquid", "unknown"):
            REGIME_GAUGE.labels(regime=r).set(1 if r == regime else 0)

    def record_alert_latency(self, alert_ts: float) -> None:
        """Record time from alert timestamp to processing start."""
        latency = time.time() - alert_ts
        ALERT_LATENCY.observe(latency)

    def register_alert_callback(self, cb: Callable[[str, float], None]) -> None:
        """Register a function to call when a metric threshold is breached."""
        self._alert_callbacks.append(cb)

    def _fire_alert(self, alert_type: str, value: float) -> None:
        for cb in self._alert_callbacks:
            try:
                cb(alert_type, value)
            except Exception:
                log.exception("metrics.callback_error")

    @property
    def p99_latency(self) -> float:
        if not self._latency_window:
            return 0.0
        sorted_latencies = sorted(self._latency_window)
        idx = int(0.99 * len(sorted_latencies))
        return sorted_latencies[min(idx, len(sorted_latencies) - 1)]
