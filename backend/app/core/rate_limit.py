"""In-process sliding-window rate limiter.

Suitable for a single API instance. For horizontal scaling, replace the store with Redis
(the interface is intentionally tiny).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitError


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(window_s - (now - q[0])))
                raise RateLimitError(f"Rate limit exceeded. Retry in {retry}s.", details={"retry_after_s": retry})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def _client_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth:
        return "tok:" + str(hash(auth))
    return "ip:" + (request.client.host if request.client else "unknown")


async def rate_limit_default(request: Request) -> None:
    limiter.check("d:" + _client_key(request), get_settings().rate_limit_per_minute)


async def rate_limit_llm(request: Request) -> None:
    """Stricter limit for endpoints that call paid LLM APIs or run heavy models."""
    key = _client_key(request)
    limiter.check("d:" + key, get_settings().rate_limit_per_minute)
    limiter.check("l:" + key, get_settings().rate_limit_llm_per_minute)
