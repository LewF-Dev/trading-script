"""
Failsafe: kill-switch logic for funded-account compliance.

Checks run after every trade cycle. Any breach triggers an emergency halt
that persists until manually cleared or the engine restarts with a clean state.
"""

from __future__ import annotations

import structlog

from engine.market_state import MarketState, PortfolioState

log = structlog.get_logger(__name__)


class FailsafeConfig:
    max_daily_loss_pct: float = 0.02       # 2 % of equity
    max_weekly_loss_pct: float = 0.05      # 5 % of equity
    max_single_trade_loss_pct: float = 0.005  # 0.5 % of equity
    max_long_exposure_pct: float = 0.25    # 25 % of equity
    max_short_exposure_pct: float = 0.25   # 25 % of equity
    max_consecutive_losses: int = 10
    min_expectancy: float = -0.01


class Failsafe:
    """
    Evaluates portfolio state against hard guardrails.

    All checks are non-blocking; the engine polls this after each cycle.
    """

    def __init__(self, config: FailsafeConfig | None = None) -> None:
        self.config = config or FailsafeConfig()

    async def check(self, market_state: MarketState) -> bool:
        """
        Returns True if the engine should continue, False if halted.

        Side-effect: calls market_state.halt() on breach.
        """
        if market_state.is_halted:
            return False

        p: PortfolioState = market_state.portfolio
        cfg = self.config

        checks = [
            (
                p.daily_pnl / p.equity < -cfg.max_daily_loss_pct,
                f"Daily loss limit breached: {p.daily_pnl / p.equity:.2%}",
            ),
            (
                p.weekly_pnl / p.equity < -cfg.max_weekly_loss_pct,
                f"Weekly loss limit breached: {p.weekly_pnl / p.equity:.2%}",
            ),
            (
                p.gross_long_exposure / p.equity > cfg.max_long_exposure_pct,
                f"Long exposure limit breached: {p.gross_long_exposure / p.equity:.2%}",
            ),
            (
                p.gross_short_exposure / p.equity > cfg.max_short_exposure_pct,
                f"Short exposure limit breached: {p.gross_short_exposure / p.equity:.2%}",
            ),
            (
                p.consecutive_losses >= cfg.max_consecutive_losses,
                f"Consecutive loss limit reached: {p.consecutive_losses}",
            ),
        ]

        for breached, reason in checks:
            if breached:
                log.error("failsafe.halt", reason=reason)
                await market_state.halt(reason)
                return False

        return True

    def check_single_trade(self, trade_loss: float, equity: float) -> bool:
        """Returns False if a single trade would exceed the per-trade loss cap."""
        pct = abs(trade_loss) / equity if equity else 0.0
        if pct > self.config.max_single_trade_loss_pct:
            log.warning(
                "failsafe.single_trade_rejected",
                loss_pct=pct,
                limit=self.config.max_single_trade_loss_pct,
            )
            return False
        return True
