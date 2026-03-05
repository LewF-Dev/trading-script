"""Tests for ConflictResolver."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from conflict.resolver import ConflictResolver
from strategies.base_strategy import Signal


def _sig(strategy: str, direction: str, confidence: float) -> Signal:
    return Signal(
        strategy=strategy,
        symbol="BTCUSDT",
        direction=direction,
        confidence=confidence,
        stop=29500.0 if direction == "long" else 30500.0,
        target=31000.0 if direction == "long" else 29000.0,
        price=30000.0,
        risk_unit=500.0,
        atr=250.0,
        timestamp=datetime.now(timezone.utc),
    )


def test_single_signal_passes():
    resolver = ConflictResolver()
    sig = _sig("TrendFollowingStrategy", "long", 0.7)
    result = resolver.resolve([sig])
    assert result == sig


def test_empty_signals():
    resolver = ConflictResolver()
    assert resolver.resolve([]) is None


def test_opposing_signals_cancel():
    resolver = ConflictResolver()
    long_sig = _sig("TrendFollowingStrategy", "long", 0.8)
    short_sig = _sig("MeanReversionStrategy", "short", 0.7)
    result = resolver.resolve([long_sig, short_sig])
    assert result is None


def test_priority_hierarchy():
    resolver = ConflictResolver()
    trend = _sig("TrendFollowingStrategy", "long", 0.6)
    breakout = _sig("BreakoutStrategy", "long", 0.9)  # higher confidence but lower priority
    result = resolver.resolve([breakout, trend])
    assert result.strategy == "TrendFollowingStrategy"


def test_flat_wins_over_directional():
    resolver = ConflictResolver()
    long_sig = _sig("TrendFollowingStrategy", "long", 0.8)
    flat_sig = _sig("MeanReversionStrategy", "flat", 0.5)
    result = resolver.resolve([long_sig, flat_sig])
    assert result.direction == "flat"


def test_same_direction_highest_confidence_wins():
    resolver = ConflictResolver()
    s1 = _sig("BreakoutStrategy", "long", 0.9)
    s2 = _sig("BreakoutStrategy", "long", 0.6)
    result = resolver.resolve([s1, s2])
    assert result.confidence == 0.9
