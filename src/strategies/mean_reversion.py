"""
MeanReversionStrategy: fades extended moves in ranging markets.

Activation criteria:
- Regime is RANGING
- Bollinger Band width below bb_width_threshold (low volatility / compression)
- Alert direction is counter to recent move (reversion signal)
- Confidence >= min_confidence

Stop: 1–1.5× ATR (tighter than trend-following).
Target: mean (EMA slow or midpoint of BB).
"""

from __future__ import annotations

from typing import Any

import structlog

from engine.market_state import MarketState, Regime
from strategies.base_strategy import BaseStrategy, Signal

log = structlog.get_logger(__name__)


class MeanReversionStrategy(BaseStrategy):
    active_regimes = {Regime.RANGING}

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.atr_stop_multiplier: float = self.config.get("atr_stop_multiplier", 1.25)
        self.risk_reward_ratio: float = self.config.get("risk_reward_ratio", 1.5)
        self.bb_width_threshold: float = self.config.get("bb_width_threshold", 0.05)
        self.risk_pct: float = self.config.get("risk_pct", 0.004)  # 0.4% equity

    def generate_signal(self, market_state: MarketState) -> Signal | None:
        alert = market_state.latest_alert
        if alert is None:
            return None

        if alert.strategy not in ("mean_reversion", self.name.lower()):
            return None

        if alert.confidence < self.min_confidence:
            return None

        # BB width filter: only trade in compressed, ranging conditions
        if alert.bb_width is not None and alert.bb_width > self.bb_width_threshold:
            log.debug(
                "mean_reversion.bb_too_wide",
                bb_width=alert.bb_width,
                threshold=self.bb_width_threshold,
            )
            return None

        atr = alert.atr
        price = alert.price
        equity = market_state.portfolio.equity

        if alert.direction == "long":
            stop = price - self.atr_stop_multiplier * atr
            # Target: revert to EMA slow or fixed RR
            mean = alert.ema_slow if alert.ema_slow else price + self.risk_reward_ratio * self.atr_stop_multiplier * atr
            target = max(mean, price + self.risk_reward_ratio * self.atr_stop_multiplier * atr)
        elif alert.direction == "short":
            stop = price + self.atr_stop_multiplier * atr
            mean = alert.ema_slow if alert.ema_slow else price - self.risk_reward_ratio * self.atr_stop_multiplier * atr
            target = min(mean, price - self.risk_reward_ratio * self.atr_stop_multiplier * atr)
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
                "bb_width": alert.bb_width,
                "ema_slow": alert.ema_slow,
                "atr_stop_multiplier": self.atr_stop_multiplier,
            },
        )

        log.info(
            "mean_reversion.signal_generated",
            direction=signal.direction,
            confidence=signal.confidence,
            rr=round(signal.risk_reward, 2),
        )
        return signal
