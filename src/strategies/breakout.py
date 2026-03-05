"""
BreakoutStrategy: trades momentum breakouts from consolidation.

Activation criteria:
- Regime is TRENDING or HIGH_VOLATILITY
- Volume ratio >= volume_threshold (confirms breakout with volume)
- Confidence >= min_confidence

Stop: just below/above the breakout level (1× ATR).
Target: 2.5× ATR extension from entry.
"""

from __future__ import annotations

from typing import Any

import structlog

from engine.market_state import MarketState, Regime
from strategies.base_strategy import BaseStrategy, Signal

log = structlog.get_logger(__name__)


class BreakoutStrategy(BaseStrategy):
    active_regimes = {Regime.TRENDING, Regime.HIGH_VOLATILITY}

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.atr_stop_multiplier: float = self.config.get("atr_stop_multiplier", 1.0)
        self.atr_target_multiplier: float = self.config.get("atr_target_multiplier", 2.5)
        self.volume_threshold: float = self.config.get("volume_threshold", 1.5)
        self.risk_pct: float = self.config.get("risk_pct", 0.004)  # 0.4% equity

    def generate_signal(self, market_state: MarketState) -> Signal | None:
        alert = market_state.latest_alert
        if alert is None:
            return None

        if alert.strategy not in ("breakout", self.name.lower()):
            return None

        if alert.confidence < self.min_confidence:
            return None

        # Volume confirmation
        if alert.volume_ratio is not None and alert.volume_ratio < self.volume_threshold:
            log.debug(
                "breakout.low_volume",
                volume_ratio=alert.volume_ratio,
                threshold=self.volume_threshold,
            )
            return None

        atr = alert.atr
        price = alert.price
        equity = market_state.portfolio.equity

        if alert.direction == "long":
            stop = price - self.atr_stop_multiplier * atr
            target = price + self.atr_target_multiplier * atr
        elif alert.direction == "short":
            stop = price + self.atr_stop_multiplier * atr
            target = price - self.atr_target_multiplier * atr
        else:
            stop = alert.stop
            target = alert.target

        risk_unit = equity * self.risk_pct

        signal = Signal(
            strategy=self.name,
            symbol=alert.symbol,
            direction=alert.direction,
            confidence=alert.confidence,
            stop=stop,
            target=target,
            price=price,
            risk_unit=risk_unit,
            atr=atr,
            timestamp=alert.timestamp,
            metadata={
                "volume_ratio": alert.volume_ratio,
                "atr_stop_multiplier": self.atr_stop_multiplier,
                "atr_target_multiplier": self.atr_target_multiplier,
            },
        )

        log.info(
            "breakout.signal_generated",
            direction=signal.direction,
            confidence=signal.confidence,
            rr=round(signal.risk_reward, 2),
        )
        return signal
