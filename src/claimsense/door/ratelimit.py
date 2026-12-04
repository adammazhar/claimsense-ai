"""A token bucket per acting identity, so one seat can't starve the systems of record (D-037)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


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
