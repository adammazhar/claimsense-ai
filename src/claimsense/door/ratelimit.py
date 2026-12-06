"""A token bucket per acting identity, so one seat can't starve the systems of record (D-037), and a
daily cap per seat, so a demo seat can't run up the model bill (D-048)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta


@dataclass
class RateLimiter:
    capacity: float = 120.0  # burst
    refill_per_second: float = 30.0
    clock: object = time.monotonic
    _buckets: dict[str, tuple[float, float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def take(self, key: str) -> float | None:
        """Spend one token. Returns None if allowed, else the seconds to wait before retrying."""
        with self._lock:
            now = self.clock()
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_second)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                return None
            self._buckets[key] = (tokens, now)
            return round((1 - tokens) / self.refill_per_second, 3)


@dataclass
class ThrottleSummary:
    """Counts the unauthenticated calls refused with 429 and audits them as one summary row per window.

    Every attempt stays traceable, but a no-token flood adds at most one row a window to the trail
    (D-043). The pending window is flushed by the next attempt after it ends, by the door's ticker,
    and at shutdown. `write(count)` is the door's audit call.
    """

    write: object  # Callable[[int], None]
    window_seconds: float = 60.0
    clock: object = time.monotonic
    _window_start: float | None = None
    _count: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def suppressed(self) -> None:
        """One more call refused with 429 in the current window."""
        self.flush_if_due()
        with self._lock:
            if self._window_start is None:
                self._window_start = self.clock()
            self._count += 1

    def flush_if_due(self) -> None:
        with self._lock:
            due = self._window_start is not None and self.clock() - self._window_start >= self.window_seconds
        if due:
            self.flush()

    def flush(self) -> None:
        """Write the pending window's summary row, if it has any suppressed calls."""
        with self._lock:
            count, self._count, self._window_start = self._count, 0, None
        if count:
            self.write(count)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class DailyCap:
    """At most `limit` recommendations per seat per UTC day (D-048).

    The door counts a seat's `get_claim` calls, because every recommendation makes exactly one: it is
    the scope gate's first call. Past the cap the call is refused with rate_limited and an audit row,
    before the claim is read and before any agent runs, so a capped seat costs nothing. The count is
    in memory: it resets at 00:00 UTC, and also when the door restarts.
    """

    limit: int
    now: Callable[[], datetime] = _utc_now
    _counts: dict[str, tuple[date, int]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def take(self, key: str) -> float | None:
        """Count one. Returns None if allowed, else the seconds until the cap resets at 00:00 UTC."""
        with self._lock:
            now = self.now()
            day, used = self._counts.get(key, (now.date(), 0))
            if day != now.date():
                day, used = now.date(), 0
            if used >= self.limit:
                midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
                return max(1.0, round((midnight - now).total_seconds()))
            self._counts[key] = (day, used + 1)
            return None

    def used(self, key: str) -> int:
        with self._lock:
            day, used = self._counts.get(key, (None, 0))
            return used if day == self.now().date() else 0
