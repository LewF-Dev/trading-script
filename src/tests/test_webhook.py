"""Tests for the webhook ingest endpoint."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from data.ingest import WebhookServer
from engine.market_state import MarketState


def _make_client() -> TestClient:
    ms = MarketState()
    run_loop = MagicMock()
    run_loop.process = AsyncMock()
    server = WebhookServer(run_loop=run_loop, market_state=ms)
    return TestClient(server.app)


def _valid_payload() -> dict:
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


def test_health_endpoint():
    client = _make_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"


def test_webhook_accepts_valid_alert():
    client = _make_client()
    resp = client.post("/webhook", json=_valid_payload())
    assert resp.status_code == 202
    assert resp.json()["status"] == "accepted"


def test_webhook_rejects_missing_field():
    client = _make_client()
    payload = _valid_payload()
    del payload["atr"]
    resp = client.post("/webhook", json=payload)
    assert resp.status_code == 422


def test_webhook_rejects_invalid_direction():
    client = _make_client()
    payload = _valid_payload()
    payload["direction"] = "sideways"
    resp = client.post("/webhook", json=payload)
    assert resp.status_code == 422


def test_status_endpoint():
    client = _make_client()
    resp = client.get("/status")
    assert resp.status_code == 200
    assert "regime" in resp.json()
