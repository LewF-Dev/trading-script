"""Tests for MarketState."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from engine.market_state import AlertPayload, MarketState, PortfolioState, Regime


@pytest.mark.asyncio
async def test_update_alert(sample_alert):
    ms = MarketState()
    await ms.update_alert(sample_alert)
    assert ms.latest_alert == sample_alert
    assert len(ms.alert_history) == 1


@pytest.mark.asyncio
async def test_alert_history_capped():
    ms = MarketState()
    for i in range(510):
        alert = AlertPayload(
            strategy="trend_following",
            symbol="BTCUSDT",
            direction="long",
            confidence=0.7,
            stop=29500.0,
            target=31000.0,
            price=30000.0,
            atr=250.0,
            timestamp=datetime.now(timezone.utc),
        )
        await ms.update_alert(alert)
    assert len(ms.alert_history) == 500


@pytest.mark.asyncio
async def test_halt_and_resume():
    ms = MarketState()
    await ms.halt("test reason")
    assert ms.is_halted
    assert ms.halt_reason == "test reason"

    await ms.resume()
    assert not ms.is_halted
    assert ms.halt_reason == ""


def test_portfolio_drawdown():
    p = PortfolioState(equity=90_000.0, peak_equity=100_000.0)
    assert abs(p.drawdown - 0.10) < 1e-9


def test_portfolio_exposure():
    p = PortfolioState(gross_long_exposure=20_000.0, gross_short_exposure=10_000.0)
    assert p.net_exposure == 10_000.0
    assert p.total_exposure == 30_000.0


@pytest.mark.asyncio
async def test_snapshot(market_state):
    snap = market_state.snapshot()
    assert snap["regime"] == "trending"
    assert "portfolio" in snap
    assert snap["portfolio"]["equity"] == 100_000.0
