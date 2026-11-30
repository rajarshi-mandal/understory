from __future__ import annotations

import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request

from ..errors import APIError
from ..settings import Settings

COORDINATOR_HEADER = "X-Coordinator-Key"
CODE_HEADER = "X-Workday-Code"
DEMO_HEADER = "X-Understory-Demo"


@dataclass(frozen=True)
class Viewer:
    coordinator: bool
    volunteer_id: str | None = None


LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def client_key(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    if peer in LOOPBACK:
        forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "")
        if forwarded.split(",")[0].strip():
            return forwarded.split(",")[0].strip()
    return peer


class AttemptLimiter:
    def __init__(self, limit: int = 10, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> deque[float]:
        failures = self._failures.setdefault(key, deque())
        cutoff = self.clock() - self.window_s
        while failures and failures[0] <= cutoff:
            failures.popleft()
        return failures

    def check(self, key: str) -> None:
        with self._lock:
            failures = self._recent(key)
            if len(failures) >= self.limit:
                wait = max(1, round(failures[0] + self.window_s - self.clock()))
                raise APIError(429, "too_many_attempts", f"Too many wrong join codes; try again in {wait} s",
                               [f"retry_after_s: {wait}"])

    def fail(self, key: str) -> None:
        with self._lock:
            self._recent(key).append(self.clock())
            if len(self._failures) > 10_000:
                for stale in [k for k, v in self._failures.items() if not v]:
                    del self._failures[stale]


def is_coordinator(request: Request, settings: Settings) -> bool:
    sent = request.headers.get(COORDINATOR_HEADER)
    if sent is None:
        return False
    if settings.coordinator_key is None:
        return True
    if secrets.compare_digest(sent.encode(), settings.coordinator_key.encode()):
        return True
    raise APIError(403, "wrong_coordinator_key", f"{COORDINATOR_HEADER} does not match UNDERSTORY_COORDINATOR_KEY")


def require_coordinator(request: Request, settings: Settings) -> Viewer:
    if settings.coordinator_key is not None and not is_coordinator(request, settings):
        raise APIError(401, "coordinator_key_required", f"Send {COORDINATOR_HEADER} for leader and coordinator actions")
    return Viewer(coordinator=True)


def workday_viewer(request: Request, settings: Settings, join_code: str | None, volunteer_id: str | None = None,
                   limiter: AttemptLimiter | None = None) -> Viewer:
    if is_coordinator(request, settings):
        return Viewer(coordinator=True, volunteer_id=volunteer_id)
    sent = request.headers.get(CODE_HEADER)
    if not sent:
        raise APIError(401, "workday_code_required", f"Send the workday's join code as {CODE_HEADER}")
    key = client_key(request)
    if limiter is not None:
        limiter.check(key)
    if join_code is None or not secrets.compare_digest(sent.strip().encode(), join_code.encode()):
        if limiter is not None:
            limiter.fail(key)
        raise APIError(403, "wrong_workday_code", "That join code is not this workday's")
    return Viewer(coordinator=False, volunteer_id=volunteer_id)


def is_demo(request: Request) -> bool:
    return request.headers.get(DEMO_HEADER, "").strip().lower() in {"1", "true", "yes"}
