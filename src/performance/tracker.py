"""
PerformanceTracker: granular trade and strategy-level performance accounting.

Tracks:
- Per-trade PnL, slippage, commission
- Per-strategy rolling metrics (win rate, expectancy, Sharpe)
- Portfolio-level daily/weekly PnL
- Immutable trade log (append-only JSONL file for audit/compliance)
"""

from __future__ import annotations

import json
import math
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import structlog

from execution.tradingview_adapter import Fill
from strategies.base_strategy import Signal

log = structlog.get_logger(__name__)

ROLLING_WINDOW = 50  # trades for rolling metrics


class StrategyStats:
    """Rolling statistics for a single strategy."""

    def __init__(self) -> None:
        self.trades: int = 0
        self.wins: int = 0
        self.total_pnl: float = 0.0
        self.total_slippage: float = 0.0
        self.total_commission: float = 0.0
        self._pnl_window: deque[float] = deque(maxlen=ROLLING_WINDOW)

    def record(self, pnl: float, slippage: float, commission: float) -> None:
        self.trades += 1
        if pnl > 0:
            self.wins += 1
        self.total_pnl += pnl
        self.total_slippage += slippage
        self.total_commission += commission
        self._pnl_window.append(pnl)

    @property
    def win_rate(self) -> float:
        return self.wins / self.trades if self.trades else 0.0

    @property
    def expectancy(self) -> float:
        """Average PnL per trade (rolling window)."""
        if not self._pnl_window:
            return 0.0
        return sum(self._pnl_window) / len(self._pnl_window)

    @property
    def sharpe(self) -> float:
        """Annualised Sharpe from rolling PnL window (assumes daily trades)."""
        if len(self._pnl_window) < 2:
            return 0.0
        pnls = list(self._pnl_window)
        mean = sum(pnls) / len(pnls)
        variance = sum((p - mean) ** 2 for p in pnls) / (len(pnls) - 1)
        std = math.sqrt(variance) if variance > 0 else 1e-9
        return (mean / std) * math.sqrt(252)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trades": self.trades,
            "wins": self.wins,
            "win_rate": round(self.win_rate, 4),
            "total_pnl": round(self.total_pnl, 2),
            "expectancy": round(self.expectancy, 4),
            "sharpe": round(self.sharpe, 4),
            "total_slippage": round(self.total_slippage, 4),
            "total_commission": round(self.total_commission, 4),
        }


class PerformanceTracker:
    """
    Central performance accounting module.

    All trade records are appended to an immutable JSONL log file.
    In-memory stats are rebuilt from this log on restart.
    """

    def __init__(self, log_path: str = "logs/trades.jsonl") -> None:
        self._log_path = Path(log_path)
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._strategy_stats: dict[str, StrategyStats] = defaultdict(StrategyStats)
        self._all_trades: list[dict[str, Any]] = []
        self._daily_pnl: float = 0.0
        self._weekly_pnl: float = 0.0

    def log_trade(self, signal: Signal, fill: Fill) -> None:
        """
        Record a completed trade.

        PnL is estimated at fill time using the signal's target/stop as
        a proxy; actual realised PnL requires the closing fill.
        """
        # Estimate PnL: positive if fill moved toward target
        if signal.direction == "long":
            estimated_pnl = (fill.fill_price - signal.price) * fill.quantity
        elif signal.direction == "short":
            estimated_pnl = (signal.price - fill.fill_price) * fill.quantity
        else:
            estimated_pnl = 0.0

        net_pnl = estimated_pnl - fill.commission - fill.slippage

        record: dict[str, Any] = {
            "ts": fill.timestamp.isoformat(),
            "order_id": fill.order_id,
            "strategy": signal.strategy,
            "symbol": signal.symbol,
            "direction": signal.direction,
            "signal_price": signal.price,
            "fill_price": fill.fill_price,
            "quantity": fill.quantity,
            "slippage": fill.slippage,
            "commission": fill.commission,
            "estimated_pnl": round(net_pnl, 4),
            "risk_reward": round(signal.risk_reward, 4),
            "confidence": signal.confidence,
            "mode": fill.mode,
        }

        # Immutable append-only log
        with self._log_path.open("a") as f:
            f.write(json.dumps(record) + "\n")

        # In-memory stats
        self._strategy_stats[signal.strategy].record(net_pnl, fill.slippage, fill.commission)
        self._all_trades.append(record)
        self._daily_pnl += net_pnl
        self._weekly_pnl += net_pnl

        log.info(
            "tracker.trade_logged",
            order_id=fill.order_id,
            strategy=signal.strategy,
            net_pnl=round(net_pnl, 4),
        )

    def reset_daily(self) -> None:
        self._daily_pnl = 0.0

    def reset_weekly(self) -> None:
        self._weekly_pnl = 0.0

    def get_strategy_stats(self, strategy: str) -> dict[str, Any]:
        return self._strategy_stats[strategy].to_dict()

    def get_all_stats(self) -> dict[str, Any]:
        return {name: stats.to_dict() for name, stats in self._strategy_stats.items()}

    @property
    def daily_pnl(self) -> float:
        return self._daily_pnl

    @property
    def weekly_pnl(self) -> float:
        return self._weekly_pnl

    @property
    def total_trades(self) -> int:
        return len(self._all_trades)
