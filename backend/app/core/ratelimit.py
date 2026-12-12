"""In-memory sliding-window rate limiter for sensitive endpoints (login, registration).

Limitation (documented): state is per process. With several API replicas a shared
store such as Redis would be needed.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, attempts: int, window_seconds: int) -> None:
        self.attempts = attempts
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, now: float | None = None) -> float | None:
        """Record an attempt. Returns seconds to wait if the limit is exceeded."""
        current = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= current - self.window:
                hits.popleft()
            if len(hits) >= self.attempts:
                return max(1.0, self.window - (current - hits[0]))
            hits.append(current)
            return None

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)
