# Operations Runbook

## Starting the Engine

```bash
# Paper mode (default)
python -m engine.main --config configs/paper.yml

# Production
BROKER_API_KEY=<key> BROKER_URL=<url> WEBHOOK_SECRET=<secret> \
  python -m engine.main --config configs/production.yml

# Docker
docker build -f docker/Dockerfile -t trading-engine .
docker run -p 8080:8080 \
  -e BROKER_API_KEY=<key> \
  -e BROKER_URL=<url> \
  -e WEBHOOK_SECRET=<secret> \
  trading-engine
```

## Health Check

```bash
curl http://localhost:8080/health
```

Response fields:
- `status`: `ok` | `halted`
- `halt_reason`: populated when halted
- `portfolio.equity`, `portfolio.daily_pnl`, `portfolio.drawdown`
- `synchronizer.queue_depth`: alert backlog depth

## Emergency Stop

The engine halts automatically when any guardrail is breached:
- Daily loss > 2% equity
- Weekly loss > 5% equity
- Long or short exposure > 25% equity
- 10 consecutive losses

To manually halt:
```bash
# Send a flat signal via the webhook, or restart with a clean state
curl -X POST http://localhost:8080/webhook \
  -H "Content-Type: application/json" \
  -d '{"strategy":"manual","symbol":"ALL","direction":"flat","confidence":1.0,"stop":0,"target":0,"price":0,"atr":1}'
```

To resume after a halt, restart the engine process. The halt state is not persisted across restarts.

## Monitoring

Prometheus metrics: `http://localhost:8080/metrics`

Key metrics:
| Metric | Description |
|--------|-------------|
| `engine_cycle_latency_seconds` | Alert processing latency |
| `engine_daily_pnl_usd` | Current day PnL |
| `engine_drawdown_pct` | Current drawdown |
| `engine_fills_total` | Total fills by mode |
| `alerts_received_total` | Total webhook alerts |
| `alerts_rejected_total` | Rejected alerts by reason |

Grafana dashboards: `infra/grafana_dashboards/`

## Logs

Trade log (immutable JSONL): `logs/trades.jsonl`
Trade explanations: `logs/explanations.jsonl`

```bash
# Tail live trades
tail -f logs/trades.jsonl | python -m json.tool

# Count trades by strategy
jq -r '.strategy' logs/trades.jsonl | sort | uniq -c
```

## Disaster Recovery

### Scenario: Engine crash mid-trade

1. Check `logs/trades.jsonl` for the last recorded fill.
2. Verify open positions with the broker directly.
3. Reconcile any discrepancy before restarting.
4. Restart with `--config configs/paper.yml` to verify connectivity before switching to production.

### Scenario: Runaway losses

1. The failsafe should have halted the engine automatically.
2. If not, kill the process: `pkill -f "engine.main"`.
3. Review `logs/trades.jsonl` for the loss sequence.
4. Adjust strategy parameters or disable the offending strategy in config.
5. Restart only after root cause is identified.

### Scenario: Webhook queue full (503 responses)

1. Check `synchronizer.queue_depth` in `/health`.
2. If the run loop is slow, check `engine_cycle_latency_seconds` in Prometheus.
3. Reduce TradingView alert frequency or increase `max_queue_size` in synchronizer.

### Scenario: Stale alerts (QA rejections)

1. Check `alerts_rejected_total{reason="stale"}` in Prometheus.
2. Verify TradingView server time matches UTC.
3. Increase `MAX_STALENESS_SECONDS` in `data/qa.py` if clock skew is the cause.

## DR Drill Schedule

| Drill | Frequency | Last Run | Outcome |
|-------|-----------|----------|---------|
| Manual halt + resume | Monthly | — | — |
| Failsafe trigger test | Monthly | — | — |
| Log rotation + backup | Weekly | — | — |
| Config reload test | Quarterly | — | — |

Update this table after each drill.

## Configuration Reference

See `configs/paper.yml` for annotated parameter descriptions.
See `configs/sample_strategies.yml` for strategy-specific tuning guidance.

## TradingView Alert Setup

1. In TradingView, open your Pine Script strategy.
2. Add an alert with "Webhook URL" set to `http://<your-server>:8080/webhook`.
3. Set the alert message to JSON format:

```json
{
  "strategy": "trend_following",
  "symbol": "{{ticker}}",
  "direction": "{{strategy.order.action}}",
  "confidence": 0.75,
  "stop": {{strategy.order.contracts}},
  "target": {{plot_0}},
  "price": {{close}},
  "atr": {{plot_1}},
  "timestamp": "{{timenow}}",
  "ema_fast": {{plot_2}},
  "ema_slow": {{plot_3}},
  "adx": {{plot_4}},
  "bb_width": {{plot_5}},
  "volume_ratio": {{plot_6}}
}
```

4. Set `WEBHOOK_SECRET` env var and configure the same secret in TradingView alert settings.
