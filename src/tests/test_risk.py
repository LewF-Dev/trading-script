"""Tests for RiskManager and Failsafe."""

from __future__ import annotations

import asyncio

import pytest

from engine.market_state import MarketState, PortfolioState
from engine.failsafe import Failsafe, FailsafeConfig
from risk.manager import RiskManager


def test_risk_manager_accepts_valid_signal():
    from strategies.base_strategy import Signal
    from datetime import datetime, timezone

    # position_size = risk_unit / per_unit_risk = 50 / 500 = 0.1 units
    # notional = 0.1 × 30000 = 3000 → 3% of 100k equity → within 25% cap
    sig = Signal(
        strategy="TrendFollowingStrategy",
        symbol="BTCUSDT",
        direction="long",
        confidence=0.75,
        stop=29500.0,
        target=31000.0,
        price=30000.0,
        risk_unit=50.0,   # small risk unit → small notional
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
    )
    rm = RiskManager()
    portfolio = PortfolioState(equity=100_000.0)
    assert rm.pre_trade_check(sig, portfolio)


def test_risk_manager_rejects_oversized_trade(sample_signal):
    rm = RiskManager({"max_single_trade_loss_pct": 0.001})  # very tight cap
    portfolio = PortfolioState(equity=100_000.0)
    # sample_signal has risk_unit=500, cap = 100 → reject
    assert not rm.pre_trade_check(sample_signal, portfolio)


def test_risk_manager_rejects_low_rr(sample_signal):
    rm = RiskManager({"min_risk_reward": 5.0})  # unreachable threshold
    portfolio = PortfolioState(equity=100_000.0)
    assert not rm.pre_trade_check(sample_signal, portfolio)


def test_risk_manager_rejects_exposure_breach(sample_signal):
    rm = RiskManager({"max_long_exposure_pct": 0.001})  # near-zero cap
    portfolio = PortfolioState(equity=100_000.0, gross_long_exposure=99_000.0)
    assert not rm.pre_trade_check(sample_signal, portfolio)


@pytest.mark.asyncio
async def test_failsafe_daily_loss():
    cfg = FailsafeConfig()
    cfg.max_daily_loss_pct = 0.02
    fs = Failsafe(cfg)
    ms = MarketState()
    ms.portfolio.equity = 100_000.0
    ms.portfolio.daily_pnl = -3_000.0  # 3% loss → breach

    result = await fs.check(ms)
    assert not result
    assert ms.is_halted


@pytest.mark.asyncio
async def test_failsafe_passes_normal():
    fs = Failsafe()
    ms = MarketState()
    ms.portfolio.equity = 100_000.0
    ms.portfolio.daily_pnl = -500.0  # 0.5% → ok

    result = await fs.check(ms)
    assert result
    assert not ms.is_halted


@pytest.mark.asyncio
async def test_failsafe_consecutive_losses():
    cfg = FailsafeConfig()
    cfg.max_consecutive_losses = 5
    fs = Failsafe(cfg)
    ms = MarketState()
    ms.portfolio.consecutive_losses = 5

    result = await fs.check(ms)
    assert not result
    assert ms.is_halted


def test_failsafe_single_trade_check():
    fs = Failsafe()
    # 0.5% of 100k = 500; trade loss 600 → reject
    assert not fs.check_single_trade(600.0, 100_000.0)
    # trade loss 400 → accept
    assert fs.check_single_trade(400.0, 100_000.0)
