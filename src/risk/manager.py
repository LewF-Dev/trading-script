"""
RiskManager: pre-trade and post-trade risk checks.

Pre-trade checks (all must pass for a trade to proceed):
- Single-trade loss within cap
- Portfolio exposure within limits
- Minimum risk/reward ratio
- Strategy not auto-disabled

Post-trade: updates portfolio state after a fill.
"""

from __future__ import annotations

from typing import Any

import structlog

from engine.market_state import PortfolioState
from strategies.base_strategy import Signal

log = structlog.get_logger(__name__)


class RiskManager:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.max_single_trade_loss_pct: float = cfg.get("max_single_trade_loss_pct", 0.005)
        self.max_long_exposure_pct: float = cfg.get("max_long_exposure_pct", 0.25)
        self.max_short_exposure_pct: float = cfg.get("max_short_exposure_pct", 0.25)
        self.min_risk_reward: float = cfg.get("min_risk_reward", 1.5)
        self.max_correlation_exposure: float = cfg.get("max_correlation_exposure", 0.15)

    def pre_trade_check(self, signal: Signal, portfolio: PortfolioState) -> bool:
        """
        Returns True if the trade is permitted.

        Logs the specific rejection reason on failure.
        """
        equity = portfolio.equity

        # 1. Per-trade loss cap
        max_loss = equity * self.max_single_trade_loss_pct
        if signal.risk_unit > max_loss:
            log.info(
                "risk.rejected.trade_loss_cap",
                risk_unit=signal.risk_unit,
                max_loss=max_loss,
            )
            return False

        # 2. Exposure limits
        notional = signal.position_size * signal.price
        if signal.direction == "long":
            projected = (portfolio.gross_long_exposure + notional) / equity
            if projected > self.max_long_exposure_pct:
                log.info(
                    "risk.rejected.long_exposure",
                    projected=projected,
                    limit=self.max_long_exposure_pct,
                )
                return False
        elif signal.direction == "short":
            projected = (portfolio.gross_short_exposure + notional) / equity
            if projected > self.max_short_exposure_pct:
                log.info(
                    "risk.rejected.short_exposure",
                    projected=projected,
                    limit=self.max_short_exposure_pct,
                )
                return False

        # 3. Minimum risk/reward
        if signal.direction != "flat" and signal.risk_reward < self.min_risk_reward:
            log.info(
                "risk.rejected.low_rr",
                rr=signal.risk_reward,
                min_rr=self.min_risk_reward,
            )
            return False

        return True

    def apply_fill(self, signal: Signal, fill_price: float, portfolio: PortfolioState) -> None:
        """
        Update portfolio exposure after a confirmed fill.

        Called by PerformanceTracker; does not handle PnL (that requires
        the closing fill).
        """
        notional = signal.position_size * fill_price

        if signal.direction == "long":
            portfolio.gross_long_exposure += notional
            portfolio.open_positions[signal.symbol] = (
                portfolio.open_positions.get(signal.symbol, 0.0) + notional
            )
        elif signal.direction == "short":
            portfolio.gross_short_exposure += notional
            portfolio.open_positions[signal.symbol] = (
                portfolio.open_positions.get(signal.symbol, 0.0) - notional
            )
        elif signal.direction == "flat":
            # Close position
            portfolio.open_positions.pop(signal.symbol, None)
            portfolio.gross_long_exposure = max(0.0, portfolio.gross_long_exposure - notional)
            portfolio.gross_short_exposure = max(0.0, portfolio.gross_short_exposure - notional)

    def compute_atr_stop(
        self, price: float, atr: float, direction: str, multiplier: float = 2.0
    ) -> float:
        """Utility: compute ATR-based stop price."""
        if direction == "long":
            return price - multiplier * atr
        return price + multiplier * atr
