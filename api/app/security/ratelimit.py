"""In-memory sliding-window rate limits.

Prompt Vault runs a single api process (see api/Dockerfile), so per-process
counters are exact. If the api is ever scaled to several processes, move these
counters to a shared store, or each process will allow the full limit.

Two limits are applied:
- `limit_agent_calls`: per user, on every endpoint that can call an LLM
  provider. This stops runaway token spending in bursts; the per-provider daily
  spend cap still applies on top of it.
- `limit_login_attempts`: per client IP, on login and first-run setup. This adds
  to the per-account lockout, which on its own cannot stop one IP from trying
  many different accounts.
"""
import math
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException, Request, status

from app.config import settings
from app.models import User
from app.security.deps import get_current_user

WINDOW_SECONDS = 60.0
_MAX_TRACKED_KEYS = 50_000


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float = WINDOW_SECONDS, now: float | None = None) -> tuple[bool, int]:
        """Records one request for `key`. Returns (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0
        now = time.monotonic() if now is None else now
        cutoff = now - window
        with self._lock:
            if len(self._hits) > _MAX_TRACKED_KEYS:
                self._evict_idle(cutoff)
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(bucket[0] + window - now))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def _evict_idle(self, cutoff: float) -> None:
        for key in [k for k, b in self._hits.items() if not b or b[-1] <= cutoff]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def _reject(retry_after: int, what: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many {what}. Try again in {retry_after} seconds.",
        headers={"Retry-After": str(retry_after)},
    )


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit_agent_calls(user: User = Depends(get_current_user)) -> None:
    allowed, retry_after = limiter.hit(f"agent:{user.id}", settings.agent_rate_limit_per_minute)
    if not allowed:
        raise _reject(retry_after, "AI requests")


def limit_login_attempts(request: Request) -> None:
    allowed, retry_after = limiter.hit(f"login:{client_ip(request)}", settings.login_rate_limit_per_minute)
    if not allowed:
        raise _reject(retry_after, "sign-in attempts")
