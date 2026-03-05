"""Tests for RegimeDetector."""

from __future__ import annotations

import pytest

from engine.market_state import MarketState, Regime
from regime.detector import RegimeDetector


def test_trending_regime(market_state):
    # ADX=30 > 25 threshold → TRENDING after 3 confirmations
    detector = RegimeDetector({"confirmation_bars": 1})
    regime = detector.detect(market_state)
    assert regime == Regime.TRENDING


def test_ranging_regime(market_state):
    market_state.latest_alert.adx = 15.0  # below range threshold
    detector = RegimeDetector({"confirmation_bars": 1})
    regime = detector.detect(market_state)
    assert regime == Regime.RANGING


def test_high_volatility_regime(market_state):
    market_state.latest_alert.bb_width = 0.12  # above volatile threshold
    detector = RegimeDetector({"confirmation_bars": 1})
    regime = detector.detect(market_state)
    assert regime == Regime.HIGH_VOLATILITY


def test_illiquid_regime_low_volume(market_state):
    market_state.latest_alert.volume_ratio = 0.2  # below illiquid threshold
    detector = RegimeDetector({"confirmation_bars": 1})
    regime = detector.detect(market_state)
    assert regime == Regime.ILLIQUID


def test_hysteresis_requires_confirmation(market_state):
    """Regime should not change until confirmation_bars consecutive readings."""
    detector = RegimeDetector({"confirmation_bars": 3})

    # Establish TRENDING with 3 consecutive readings
    for _ in range(3):
        detector.detect(market_state)
    assert detector.current_regime == Regime.TRENDING

    # Switch to RANGING — should not take effect until 3 consecutive readings
    market_state.latest_alert.adx = 15.0
    r1 = detector.detect(market_state)
    r2 = detector.detect(market_state)
    # Only 2 RANGING readings — still TRENDING
    assert r2 == Regime.TRENDING

    r3 = detector.detect(market_state)
    # 3rd consecutive RANGING reading — now transitions
    assert r3 == Regime.RANGING


def test_no_alert_returns_current(market_state):
    detector = RegimeDetector({"confirmation_bars": 1})
    detector.detect(market_state)  # establish TRENDING
    market_state.latest_alert = None
    regime = detector.detect(market_state)
    assert regime == Regime.TRENDING
