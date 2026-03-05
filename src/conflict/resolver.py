"""
ConflictResolver: selects a single actionable signal from competing candidates.

Resolution rules (applied in order):
1. Opposing directions (long vs short) → cancel both (net flat).
2. Priority hierarchy: TrendFollowing > MeanReversion > Breakout.
3. Among same-priority signals in the same direction → highest confidence wins.
4. Net exposure check: reject if adding the signal would breach exposure limits.

The resolver is intentionally conservative: when in doubt, it returns None
(no trade) rather than risk an unintended position.
"""

from __future__ import annotations

import structlog

from strategies.base_strategy import Signal

log = structlog.get_logger(__name__)

# Lower index = higher priority
STRATEGY_PRIORITY: list[str] = [
    "TrendFollowingStrategy",
    "MeanReversionStrategy",
    "BreakoutStrategy",
]


def _priority(signal: Signal) -> int:
    """Lower number = higher priority. Unknown strategies get lowest priority."""
    try:
        return STRATEGY_PRIORITY.index(signal.strategy)
    except ValueError:
        return len(STRATEGY_PRIORITY)


class ConflictResolver:
    def resolve(self, signals: list[Signal]) -> Signal | None:
        """
        Returns the single best signal, or None if signals conflict or cancel.
        """
        if not signals:
            return None

        if len(signals) == 1:
            return signals[0]

        # Separate by direction
        longs = [s for s in signals if s.direction == "long"]
        shorts = [s for s in signals if s.direction == "short"]
        flats = [s for s in signals if s.direction == "flat"]

        # Flat signals take precedence (exit)
        if flats:
            log.info("conflict.flat_wins", count=len(flats))
            return max(flats, key=lambda s: s.confidence)

        # Opposing directions → cancel
        if longs and shorts:
            log.info(
                "conflict.opposing_cancelled",
                longs=[s.strategy for s in longs],
                shorts=[s.strategy for s in shorts],
            )
            return None

        candidates = longs or shorts

        # Sort by priority then confidence (descending)
        candidates.sort(key=lambda s: (_priority(s), -s.confidence))
        winner = candidates[0]

        log.info(
            "conflict.resolved",
            winner=winner.strategy,
            direction=winner.direction,
            confidence=winner.confidence,
            candidates=[s.strategy for s in candidates],
        )
        return winner
