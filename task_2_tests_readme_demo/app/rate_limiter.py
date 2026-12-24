"""In-memory sliding-window rate limiter per user."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, status


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 5, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, user_id: str, now: float | None = None) -> int:
        ts = time.time() if now is None else now
        bucket = self._buckets[user_id]
        while bucket and (ts - bucket[0]) >= self.window_seconds:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (ts - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Rate limit exceeded ({self.max_requests} requests per "
                    f"{self.window_seconds}s). Retry in {retry_after}s."
                ),
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(ts)
        return self.max_requests - len(bucket)

    def reset(self) -> None:
        self._buckets.clear()
