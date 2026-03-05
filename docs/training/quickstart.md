# Quickstart Guide

## Prerequisites

- Python 3.11+
- TradingView account with webhook alerts enabled
- (Optional) Broker API credentials for live trading

## Installation

```bash
git clone https://github.com/LewF-Dev/trading-script.git
cd trading-script
pip install -e ".[dev]"
```

## Running in Paper Mode

```bash
python -m engine.main --config configs/paper.yml
```

The engine starts a webhook server on port 8080. Send a test alert:

```bash
curl -X POST http://localhost:8080/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "strategy": "trend_following",
    "symbol": "BTCUSDT",
    "direction": "long",
    "confidence": 0.75,
    "stop": 29500.0,
    "target": 31000.0,
    "price": 30000.0,
    "atr": 250.0,
    "timestamp": "2024-01-15T10:30:00Z",
    "ema_fast": 29800.0,
    "ema_slow": 29200.0,
    "adx": 30.0,
    "bb_width": 0.04,
    "volume_ratio": 1.8
  }'
```

Check the result:
```bash
curl http://localhost:8080/health
```

## Running Tests

```bash
pytest src/tests/ -v
```

## Adding a New Strategy

1. Create `src/strategies/my_strategy.py` extending `BaseStrategy`.
2. Implement `generate_signal(market_state) -> Signal | None`.
3. Set `active_regimes` to the regimes where your strategy applies.
4. Register it in `src/engine/main.py` → `build_engine()`.
5. Add config section to `configs/paper.yml`.
6. Write tests in `src/tests/test_my_strategy.py`.

## Sandbox Mode

Set `execution.mode: paper` in your config (default). All trades are
simulated with configurable slippage. No real orders are sent.

## Key Concepts

**Regime**: The engine classifies market conditions (Trending, Ranging,
High Volatility, Illiquid) from indicators in the TradingView alert.
Strategies only activate in their designated regimes.

**Signal**: A strategy's trade recommendation (direction, stop, target,
confidence). Multiple signals are resolved to one by the ConflictResolver.

**Failsafe**: Hard guardrails that halt the engine on loss limit breaches.
These cannot be overridden by strategy logic.

**Self-Refinement**: After 50+ trades, the engine runs Optuna optimisation
in the background to tune strategy parameters within safe bounds.
