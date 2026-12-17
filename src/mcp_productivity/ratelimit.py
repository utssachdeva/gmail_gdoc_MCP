"""In-process sliding-window rate limiter."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from mcp_productivity.errors import ErrorCode, ToolError


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_hour: int) -> None:
        now = time.monotonic()
        cutoff = now - 3600.0
        with self._lock:
            window = self._windows[key]
            while window and window[0] < cutoff:
                window.popleft()
            if len(window) >= limit_per_hour:
                raise ToolError(
                    ErrorCode.RATE_LIMITED,
                    f"Rate limit exceeded for {key}: {limit_per_hour} per hour.",
                    retryable=True,
                )
            window.append(now)

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


# Process-wide limiter
limiter = RateLimiter()
