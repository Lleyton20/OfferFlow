"""A small in-process sliding-window rate limiter.

Fine for a single API instance (the Render deployment). Behind several instances
this would move to a shared store such as Redis, since each process would
otherwise enforce its own separate budget.
"""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request

# Every limiter registers itself here so tests (and process startup) can clear
# all budgets at once instead of tracking each limiter individually.
_all_limiters: list["RateLimiter"] = []

# Bound memory: an attacker rotating keys (IPs, emails) could otherwise grow
# _hits forever. Past this many keys, expired windows are swept on each check.
_SWEEP_THRESHOLD = 10_000


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        _all_limiters.append(self)

    def check(self, key: str) -> None:
        """Record one hit for `key`, or raise 429 if its budget is spent."""
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > _SWEEP_THRESHOLD:
                self._sweep(now)
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                retry_after = int(self.window - (now - hits[0])) + 1
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please try again shortly.",
                    headers={"Retry-After": str(retry_after)},
                )
            hits.append(now)

    def _sweep(self, now: float) -> None:
        expired = [
            key for key, hits in self._hits.items() if not hits or now - hits[-1] > self.window
        ]
        for key in expired:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def reset_all() -> None:
    """Clear every limiter's budget. Called on process startup (a fresh
    process starts with empty budgets anyway) and available to tests."""
    for limiter in _all_limiters:
        limiter.reset()


# Shared budget for the endpoints that can spend Anthropic tokens (assistant
# chat, resume tailoring, mock-question generation): 60 calls/hour/user
# across all of them, so no single account can run up the API bill.
ai_limiter = RateLimiter(limit=60, window_seconds=3600)

# Assistant tools only read the user's own tracked data (no LLM cost), so
# they get a looser budget — this just stops scripted hammering.
assistant_tool_limiter = RateLimiter(limit=120, window_seconds=3600)


def client_ip(request: Request) -> str:
    # Render (and most hosts) put the original client first in X-Forwarded-For.
    # Note this trusts the header: correct behind Render's proxy, which sets
    # it, but do not expose this app directly to the internet without a proxy
    # that overwrites X-Forwarded-For, or clients could spoof their IP.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
