"""
RegimeDetector: classifies current market regime from alert-derived indicators.

Regime classification uses composite indicators forwarded from Pine Script
via the TradingView alert payload. Hysteresis prevents rapid regime flipping:
a new regime must be confirmed for `confirmation_bars` consecutive alerts.

Regime priority (highest to lowest):
  ILLIQUID → HIGH_VOLATILITY → TRENDING → RANGING → UNKNOWN
"""

from __future__ import annotations

from collections import deque
from typing import Any

import structlog

from engine.market_state import AlertPayload, MarketState, Regime

log = structlog.get_logger(__name__)


class RegimeDetector:
    """
    Stateful regime classifier with hysteresis.

    Thresholds are configurable; defaults match the spec guardrails.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.adx_trend_threshold: float = cfg.get("adx_trend_threshold", 25.0)
        self.adx_range_threshold: float = cfg.get("adx_range_threshold", 20.0)
        self.bb_width_volatile: float = cfg.get("bb_width_volatile", 0.08)
        self.bb_width_illiquid: float = cfg.get("bb_width_illiquid", 0.01)
        self.volume_illiquid: float = cfg.get("volume_illiquid", 0.3)
        self.confirmation_bars: int = cfg.get("confirmation_bars", 3)

        # Hysteresis: track candidate regime and confirmation count
        self._candidate: Regime = Regime.UNKNOWN
        self._confirmation_count: int = 0
        self._current: Regime = Regime.UNKNOWN

        # Rolling window for smoothing
        self._history: deque[Regime] = deque(maxlen=10)

    def detect(self, market_state: MarketState) -> Regime:
        """
        Classify regime from the latest alert's indicator fields.

        Falls back to the previous regime if indicators are absent.
        """
        alert = market_state.latest_alert
        if alert is None:
            return self._current

        raw_regime = self._classify(alert)
        self._history.append(raw_regime)

        # Hysteresis: require confirmation_bars consecutive identical readings
        if raw_regime == self._candidate:
            self._confirmation_count += 1
        else:
            self._candidate = raw_regime
            self._confirmation_count = 1

        if self._confirmation_count >= self.confirmation_bars:
            if raw_regime != self._current:
                log.info(
                    "regime.transition",
                    from_regime=self._current.value,
                    to_regime=raw_regime.value,
                    confirmations=self._confirmation_count,
                )
            self._current = raw_regime

        return self._current

    def _classify(self, alert: AlertPayload) -> Regime:
        """Single-alert regime classification (no hysteresis)."""
        adx = alert.adx
        bb_width = alert.bb_width
        volume_ratio = alert.volume_ratio

        # Illiquid: very low volume or extremely tight bands
        if volume_ratio is not None and volume_ratio < self.volume_illiquid:
            return Regime.ILLIQUID
        if bb_width is not None and bb_width < self.bb_width_illiquid:
            return Regime.ILLIQUID

        # High volatility: wide Bollinger Bands
        if bb_width is not None and bb_width > self.bb_width_volatile:
            return Regime.HIGH_VOLATILITY

        # Trending: strong ADX
        if adx is not None:
            if adx >= self.adx_trend_threshold:
                return Regime.TRENDING
            if adx < self.adx_range_threshold:
                return Regime.RANGING

        # EMA alignment as fallback trend indicator
        if alert.ema_fast is not None and alert.ema_slow is not None:
            ema_spread = abs(alert.ema_fast - alert.ema_slow) / alert.ema_slow
            if ema_spread > 0.005:  # 0.5% spread → trending
                return Regime.TRENDING
            return Regime.RANGING

        return Regime.UNKNOWN

    @property
    def current_regime(self) -> Regime:
        return self._current
