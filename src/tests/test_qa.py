"""Tests for AlertQA validation."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from data.qa import AlertQA


def _base_raw() -> dict:
    return {
        "strategy": "trend_following",
        "symbol": "BTCUSDT",
        "direction": "long",
        "confidence": 0.75,
        "stop": 29500.0,
        "target": 31000.0,
        "price": 30000.0,
        "atr": 250.0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def test_valid_alert():
    qa = AlertQA()
    valid, reason = qa.validate(_base_raw())
    assert valid
    assert reason == ""


def test_missing_field():
    qa = AlertQA()
    raw = _base_raw()
    del raw["atr"]
    valid, reason = qa.validate(raw)
    assert not valid
    assert "missing" in reason


def test_invalid_direction():
    qa = AlertQA()
    raw = _base_raw()
    raw["direction"] = "sideways"
    valid, reason = qa.validate(raw)
    assert not valid
    assert "direction" in reason


def test_confidence_out_of_range():
    qa = AlertQA()
    raw = _base_raw()
    raw["confidence"] = 1.5
    valid, reason = qa.validate(raw)
    assert not valid


def test_long_stop_above_price():
    qa = AlertQA()
    raw = _base_raw()
    raw["stop"] = 31000.0  # stop above price for long
    valid, reason = qa.validate(raw)
    assert not valid
    assert "stop" in reason


def test_short_stop_below_price():
    qa = AlertQA()
    raw = _base_raw()
    raw["direction"] = "short"
    raw["stop"] = 29000.0   # stop below price for short
    raw["target"] = 28000.0
    valid, reason = qa.validate(raw)
    assert not valid


def test_duplicate_detection():
    qa = AlertQA()
    raw = _base_raw()
    valid1, _ = qa.validate(raw)
    valid2, reason2 = qa.validate(raw)
    assert valid1
    assert not valid2
    assert "duplicate" in reason2


def test_flat_direction_valid():
    qa = AlertQA()
    raw = _base_raw()
    raw["direction"] = "flat"
    raw["stop"] = 29500.0
    raw["target"] = 31000.0
    valid, _ = qa.validate(raw)
    assert valid
