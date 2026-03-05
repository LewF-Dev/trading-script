# Adaptive Multi-Strategy Trading Engine

A modular, regime-aware trading engine that receives TradingView webhook alerts and executes paper or live trades with adaptive risk management and self-refinement.

## Architecture

```
TradingView Alert (webhook)
        │
        ▼
  [Ingest / QA]          ← validates, deduplicates, normalises
        │
  [Synchronizer]         ← serialises concurrent alerts
        │
  [RegimeDetector]       ← classifies market: Trending/Ranging/HighVol/Illiquid
        │
  [Strategies]           ← active strategies generate Signals
  TrendFollowing / MeanReversion / Breakout
        │
  [CapitalAllocator]     ← scales risk_unit per allocation mode
        │
  [ConflictResolver]     ← selects one signal from competing candidates
        │
  [RiskManager]          ← pre-trade checks (exposure, R:R, per-trade cap)
        │
  [TradingViewAdapter]   ← paper simulation or live broker order
        │
  [PerformanceTracker / TradeExplainer / MetricsMonitor]
  [SelfRefinementModule] ← background Optuna optimisation
  [Failsafe]             ← kill switch on guardrail breach
```

## Quickstart

```bash
pip install -e ".[dev]"
python -m engine.main --config configs/paper.yml
```

Send a test alert:
```bash
curl -X POST http://localhost:8080/webhook \
  -H "Content-Type: application/json" \
  -d '{"strategy":"trend_following","symbol":"BTCUSDT","direction":"long","confidence":0.75,"stop":29500.0,"target":31000.0,"price":30000.0,"atr":250.0,"timestamp":"2024-01-15T10:30:00Z","ema_fast":29800.0,"ema_slow":29200.0,"adx":30.0,"bb_width":0.04,"volume_ratio":1.8}'
```

## Risk Guardrails

| Guardrail | Default |
|-----------|---------|
| Max daily loss | 2% equity |
| Max weekly loss | 5% equity |
| Max single-trade loss | 0.5% equity |
| Max long/short exposure | 25% equity each |
| Strategy disable: consecutive losses | 10 |
| Strategy disable: expectancy | < -0.01 |

## Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/webhook` | POST | Receive TradingView alert |
| `/health` | GET | Engine status and portfolio snapshot |
| `/status` | GET | Full market state snapshot |
| `/metrics` | GET | Prometheus metrics |

## Tests

```bash
pytest src/tests/ -v --cov=src
```

## Project Structure

```
src/
├── engine/       # Orchestration: main, run_loop, scheduler, failsafe
├── data/         # Webhook ingest, QA validation, synchronizer
├── strategies/   # BaseStrategy + TrendFollowing, MeanReversion, Breakout
├── regime/       # Regime detection with hysteresis
├── capital/      # Capital allocation (equal, performance, regime)
├── conflict/     # Signal conflict resolution
├── risk/         # Pre-trade risk checks
├── execution/    # TradingView adapter (paper + live)
├── performance/  # Trade tracker, explainer, Prometheus metrics
├── self_refine/  # Optuna optimisation, ensemble management, RL scaffold
├── utils/        # Logging, security
└── tests/        # Unit + integration tests
configs/          # paper.yml, production.yml, sample_strategies.yml
docs/             # runbook.md, training/quickstart.md
infra/            # Grafana dashboard JSON
docker/           # Dockerfile
```

## Live Trading

Set credentials as environment variables (never in config files):
```bash
export BROKER_API_KEY=<key>
export BROKER_URL=<url>
export WEBHOOK_SECRET=<secret>
python -m engine.main --config configs/production.yml
```

See `docs/runbook.md` for TradingView alert format, DR procedures, and monitoring setup.
