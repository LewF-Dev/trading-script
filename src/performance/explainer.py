"""
TradeExplainer: logs human-readable rationale for every executed trade.

Rationale includes: regime, active strategy, signal confidence, R:R,
indicator values, and why competing signals were not chosen.

Output goes to structured logs (structlog) and an optional JSONL file
for offline analysis and compliance review.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import structlog

from engine.market_state import MarketState, Regime
from execution.tradingview_adapter import Fill
from strategies.base_strategy import Signal

log = structlog.get_logger(__name__)


class TradeExplainer:
    def __init__(self, log_path: str = "logs/explanations.jsonl") -> None:
        self._log_path = Path(log_path)
        self._log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        signal: Signal,
        fill: Fill,
        regime: Regime,
        market_state: MarketState,
    ) -> None:
        explanation = self._build(signal, fill, regime, market_state)

        # Structured log for ELK/Grafana
        log.info("explainer.trade", **explanation)

        # Append to JSONL for offline review
        with self._log_path.open("a") as f:
            f.write(json.dumps(explanation) + "\n")

    def _build(
        self,
        signal: Signal,
        fill: Fill,
        regime: Regime,
        market_state: MarketState,
    ) -> dict[str, Any]:
        alert = market_state.latest_alert

        return {
            "ts": datetime.now(timezone.utc).isoformat(),
            "order_id": fill.order_id,
            "strategy": signal.strategy,
            "symbol": signal.symbol,
            "direction": signal.direction,
            "regime": regime.value,
            "confidence": signal.confidence,
            "risk_reward": round(signal.risk_reward, 3),
            "fill_price": fill.fill_price,
            "stop": signal.stop,
            "target": signal.target,
            "risk_unit": signal.risk_unit,
            "position_size": round(signal.position_size, 6),
            "indicators": {
                "adx": alert.adx if alert else None,
                "ema_fast": alert.ema_fast if alert else None,
                "ema_slow": alert.ema_slow if alert else None,
                "bb_width": alert.bb_width if alert else None,
                "volume_ratio": alert.volume_ratio if alert else None,
                "atr": signal.atr,
            },
            "portfolio_at_entry": {
                "equity": market_state.portfolio.equity,
                "daily_pnl": market_state.portfolio.daily_pnl,
                "drawdown": round(market_state.portfolio.drawdown, 4),
                "net_exposure": round(market_state.portfolio.net_exposure, 2),
            },
            "signal_metadata": signal.metadata,
        }
