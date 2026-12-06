"""Sliding-window rate limiter (Task 4).

This is an **in-process** limiter. It needs no new dependency and is exact for a single
worker, but each worker process keeps its own counters, so with N workers the effective
limit is up to N times higher. Task 23 (production readiness) should swap the backend for
Redis behind the same ``RateLimiter`` interface; callers do not change.

Client IPs come from the socket peer. ``X-Forwarded-For`` is intentionally not trusted
here: it is client-controlled unless a known proxy overwrites it. Configure that when the
Nginx deployment (Task 25) is in place.
"""

import time
from collections import defaultdict, deque
from functools import lru_cache

from fastapi import HTTPException, Request, status


class RateLimiter:
    def __init__(self) -> None:
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, *, limit: int, window_seconds: int) -> None:
        """Record one attempt; raise 429 (with ``Retry-After``) once over ``limit``."""
        now = time.monotonic()
        window_start = now - window_seconds
        hits = self._hits[key]
        while hits and hits[0] <= window_start:
            hits.popleft()
        if len(hits) >= limit:
            retry_after = max(1, int(hits[0] + window_seconds - now) + 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )
        hits.append(now)

    def reset(self) -> None:
        self._hits.clear()


@lru_cache
def get_rate_limiter() -> RateLimiter:
    return RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
