"""
TrendFollowingStrategy: acts on TradingView trend alerts.

Activation criteria (derived from alert payload):
- Regime is TRENDING
- EMA fast > EMA slow (long) or EMA fast < EMA slow (short)
- ADX >= adx_threshold (trend strength confirmation)
- Alert direction matches EMA alignment
- Confidence >= min_confidence

Stop: 2× ATR from entry (configurable via atr_stop_multiplier).
Target: price + risk_reward_ratio × (price - stop).
"""

from __future__ import annotations

from typing import Any

import structlog

from engine.market_state import MarketState, Regime
from strategies.base_strategy import BaseStrategy, Signal

log = structlog.get_logger(__name__)


class TrendFollowingStrategy(BaseStrategy):
    active_regimes = {Regime.TRENDING}

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.adx_threshold: float = self.config.get("adx_threshold", 25.0)
        self.atr_stop_multiplier: float = self.config.get("atr_stop_multiplier", 2.0)
        self.risk_reward_ratio: float = self.config.get("risk_reward_ratio", 2.0)
        self.risk_pct: float = self.config.get("risk_pct", 0.005)  # 0.5% equity per trade

    def generate_signal(self, market_state: MarketState) -> Signal | None:
        alert = market_state.latest_alert
        if alert is None:
            return None

        # Only respond to alerts tagged for this strategy
        if alert.strategy not in ("trend_following", self.name.lower()):
            return None

        if alert.confidence < self.min_confidence:
            log.debug("trend.low_confidence", confidence=alert.confidence)
            return None

        # EMA alignment check
        if alert.ema_fast is not None and alert.ema_slow is not None:
            ema_aligned = (
                (alert.direction == "long" and alert.ema_fast > alert.ema_slow)
                or (alert.direction == "short" and alert.ema_fast < alert.ema_slow)
                or alert.direction == "flat"
            )
            if not ema_aligned:
                log.debug("trend.ema_misaligned", direction=alert.direction)
                return None

        # ADX strength check
        if alert.adx is not None and alert.adx < self.adx_threshold:
            log.debug("trend.weak_adx", adx=alert.adx, threshold=self.adx_threshold)
            return None

        # Compute stop and target from ATR
        atr = alert.atr
        price = alert.price
        equity = market_state.portfolio.equity

        if alert.direction == "long":
            stop = price - self.atr_stop_multiplier * atr
            target = price + self.risk_reward_ratio * self.atr_stop_multiplier * atr
        elif alert.direction == "short":
            stop = price + self.atr_stop_multiplier * atr
            target = price - self.risk_reward_ratio * self.atr_stop_multiplier * atr
        else:
            # flat / exit signal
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
                "adx": alert.adx,
                "ema_fast": alert.ema_fast,
                "ema_slow": alert.ema_slow,
                "atr_stop_multiplier": self.atr_stop_multiplier,
            },
        )

        log.info(
            "trend.signal_generated",
            direction=signal.direction,
            confidence=signal.confidence,
            rr=round(signal.risk_reward, 2),
        )
        return signal
