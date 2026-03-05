"""Shared pytest fixtures."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from engine.market_state import AlertPayload, MarketState, PortfolioState, Regime
from strategies.base_strategy import Signal


@pytest.fixture
def sample_alert() -> AlertPayload:
    return AlertPayload(
        strategy="trend_following",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.75,
        stop=29500.0,
        target=31000.0,
        price=30000.0,
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
        ema_fast=29800.0,
        ema_slow=29200.0,
        adx=30.0,
        bb_width=0.04,
        volume_ratio=1.8,
    )


@pytest.fixture
def market_state(sample_alert) -> MarketState:
    ms = MarketState()
    ms.latest_alert = sample_alert
    ms.regime = Regime.TRENDING
    ms.portfolio = PortfolioState(equity=100_000.0, cash=100_000.0, peak_equity=100_000.0)
    return ms


@pytest.fixture
def sample_signal() -> Signal:
    return Signal(
        strategy="TrendFollowingStrategy",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.75,
        stop=29500.0,
        target=31000.0,
        price=30000.0,
        risk_unit=500.0,
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
    )
