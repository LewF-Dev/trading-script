"""Tests for strategy signal generation."""

from __future__ import annotations

import pytest

from engine.market_state import Regime
from strategies.breakout import BreakoutStrategy
from strategies.mean_reversion import MeanReversionStrategy
from strategies.trend_following import TrendFollowingStrategy


def test_trend_following_generates_signal(market_state):
    strat = TrendFollowingStrategy()
    signal = strat.generate_signal(market_state)
    assert signal is not None
    assert signal.direction == "long"
    assert signal.risk_reward >= 1.5


def test_trend_following_inactive_in_ranging(market_state):
    strat = TrendFollowingStrategy()
    assert not strat.is_active(Regime.RANGING)


def test_trend_following_low_confidence_rejected(market_state):
    strat = TrendFollowingStrategy({"min_confidence": 0.9})
    signal = strat.generate_signal(market_state)
    assert signal is None


def test_trend_following_weak_adx_rejected(market_state):
    strat = TrendFollowingStrategy({"adx_threshold": 50.0})
    signal = strat.generate_signal(market_state)
    assert signal is None


def test_mean_reversion_active_in_ranging(market_state):
    strat = MeanReversionStrategy()
    assert strat.is_active(Regime.RANGING)
    assert not strat.is_active(Regime.TRENDING)


def test_mean_reversion_bb_too_wide_rejected(market_state):
    market_state.latest_alert.strategy = "mean_reversion"
    market_state.latest_alert.bb_width = 0.10  # above threshold
    strat = MeanReversionStrategy({"bb_width_threshold": 0.05})
    signal = strat.generate_signal(market_state)
    assert signal is None


def test_breakout_volume_filter(market_state):
    market_state.latest_alert.strategy = "breakout"
    market_state.latest_alert.volume_ratio = 1.0  # below threshold
    strat = BreakoutStrategy({"volume_threshold": 1.5})
    signal = strat.generate_signal(market_state)
    assert signal is None


def test_breakout_generates_signal(market_state):
    market_state.latest_alert.strategy = "breakout"
    market_state.latest_alert.volume_ratio = 2.0
    strat = BreakoutStrategy()
    signal = strat.generate_signal(market_state)
    assert signal is not None
    assert signal.direction == "long"


def test_strategy_auto_disable():
    strat = TrendFollowingStrategy({"max_consecutive_losses": 3, "min_expectancy": -0.01})
    for _ in range(3):
        strat.update_performance(-100.0)
    assert not strat.enabled


def test_signal_risk_reward():
    from strategies.base_strategy import Signal
    from datetime import datetime, timezone

    sig = Signal(
        strategy="test",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.7,
        stop=29000.0,
        target=32000.0,
        price=30000.0,
        risk_unit=500.0,
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
    )
    # risk = 1000, reward = 2000 → R:R = 2.0
    assert abs(sig.risk_reward - 2.0) < 1e-9


def test_signal_position_size():
    from strategies.base_strategy import Signal
    from datetime import datetime, timezone

    sig = Signal(
        strategy="test",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.7,
        stop=29500.0,
        target=31000.0,
        price=30000.0,
        risk_unit=500.0,  # risk $500
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
    )
    # per-unit risk = 30000 - 29500 = 500; size = 500/500 = 1.0
    assert abs(sig.position_size - 1.0) < 1e-9
