"""
TradingViewAdapter: translates Signals into broker orders.

In paper mode (default), orders are simulated locally with realistic
slippage and fill modelling. In live mode, the adapter forwards orders
to a broker API (e.g., Alpaca, IBKR) via HTTP.

The adapter is intentionally broker-agnostic at the interface level;
swap out _execute_live() to target a different broker without touching
the rest of the engine.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import structlog
from tenacity import retry, stop_after_attempt, wait_exponential

from engine.market_state import MarketState
from strategies.base_strategy import Signal

log = structlog.get_logger(__name__)


@dataclass
class Fill:
    """Confirmed order fill returned to the run loop."""

    signal: Signal
    fill_price: float
    quantity: float
    slippage: float         # $ slippage vs signal price
    commission: float
    timestamp: datetime
    order_id: str
    mode: str               # "paper" | "live"


class TradingViewAdapter:
    """
    Execution adapter supporting paper and live modes.

    Paper mode simulates fills with configurable slippage and commission.
    Live mode sends orders to a broker REST API.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.mode: str = cfg.get("mode", "paper")
        self.broker_url: str = cfg.get("broker_url", "")
        self.api_key: str = cfg.get("api_key", "")
        self.slippage_bps: float = cfg.get("slippage_bps", 2.0)   # basis points
        self.commission_pct: float = cfg.get("commission_pct", 0.001)  # 0.1%
        self.timeout_s: float = cfg.get("timeout_s", 5.0)
        self._order_counter: int = 0

    async def execute(self, signal: Signal, market_state: MarketState) -> Fill | None:
        """
        Execute a signal. Returns Fill on success, None on failure.

        Flat signals close the position; no fill object is returned for
        flat signals that have no open position to close.
        """
        if market_state.is_halted:
            log.warning("adapter.halted", reason=market_state.halt_reason)
            return None

        if signal.direction == "flat":
            return await self._handle_flat(signal, market_state)

        if self.mode == "paper":
            return await self._execute_paper(signal)
        return await self._execute_live(signal)

    async def _execute_paper(self, signal: Signal) -> Fill:
        """Simulate a fill with random slippage within configured bounds."""
        # Simulate network/exchange latency
        await asyncio.sleep(random.uniform(0.001, 0.01))

        slippage_pct = (self.slippage_bps / 10_000) * random.uniform(0.5, 1.5)
        if signal.direction == "long":
            fill_price = signal.price * (1 + slippage_pct)
        else:
            fill_price = signal.price * (1 - slippage_pct)

        quantity = signal.position_size
        commission = fill_price * quantity * self.commission_pct
        slippage_dollars = abs(fill_price - signal.price) * quantity

        self._order_counter += 1
        fill = Fill(
            signal=signal,
            fill_price=fill_price,
            quantity=quantity,
            slippage=slippage_dollars,
            commission=commission,
            timestamp=datetime.now(timezone.utc),
            order_id=f"PAPER-{self._order_counter:06d}",
            mode="paper",
        )

        log.info(
            "adapter.paper_fill",
            order_id=fill.order_id,
            strategy=signal.strategy,
            direction=signal.direction,
            fill_price=round(fill_price, 4),
            quantity=round(quantity, 6),
            slippage_usd=round(slippage_dollars, 4),
        )
        return fill

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=4))
    async def _execute_live(self, signal: Signal) -> Fill | None:
        """
        Forward order to broker REST API.

        Retries up to 3 times with exponential backoff on transient failures.
        """
        import httpx

        payload = {
            "symbol": signal.symbol,
            "side": signal.direction,
            "qty": round(signal.position_size, 6),
            "type": "market",
            "stop_loss": signal.stop,
            "take_profit": signal.target,
            "client_order_id": f"TE-{signal.strategy}-{int(signal.timestamp.timestamp())}",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(
                    f"{self.broker_url}/orders",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                resp.raise_for_status()
                data = resp.json()

            self._order_counter += 1
            fill_price = float(data.get("fill_price", signal.price))
            quantity = float(data.get("filled_qty", signal.position_size))
            commission = fill_price * quantity * self.commission_pct

            fill = Fill(
                signal=signal,
                fill_price=fill_price,
                quantity=quantity,
                slippage=abs(fill_price - signal.price) * quantity,
                commission=commission,
                timestamp=datetime.now(timezone.utc),
                order_id=data.get("order_id", f"LIVE-{self._order_counter:06d}"),
                mode="live",
            )
            log.info("adapter.live_fill", order_id=fill.order_id, fill_price=fill_price)
            return fill

        except Exception as exc:
            log.error("adapter.live_error", error=str(exc), strategy=signal.strategy)
            raise

    async def _handle_flat(self, signal: Signal, market_state: MarketState) -> Fill | None:
        """Close any open position for the signal's symbol."""
        open_pos = market_state.portfolio.open_positions.get(signal.symbol, 0.0)
        if open_pos == 0.0:
            log.debug("adapter.flat_no_position", symbol=signal.symbol)
            return None

        # Simulate close fill
        await asyncio.sleep(random.uniform(0.001, 0.005))
        self._order_counter += 1
        fill = Fill(
            signal=signal,
            fill_price=signal.price,
            quantity=abs(open_pos) / signal.price,
            slippage=0.0,
            commission=abs(open_pos) * self.commission_pct,
            timestamp=datetime.now(timezone.utc),
            order_id=f"CLOSE-{self._order_counter:06d}",
            mode=self.mode,
        )
        log.info("adapter.position_closed", symbol=signal.symbol, order_id=fill.order_id)
        return fill
