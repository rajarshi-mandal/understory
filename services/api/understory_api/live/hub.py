from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import signal
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .auth import Viewer

log = logging.getLogger(__name__)

BUFFER_EVENTS = 1000
MAX_BACKLOG = 5000

_SAME: Any = object()


def dumps(data: dict[str, Any]) -> str:
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class LiveEvent:
    id: int
    workday_id: str
    type: str
    leader: str
    public: str | None
    visible_to: frozenset[str] | None = None

    def payload_for(self, viewer: Viewer) -> str | None:
        if viewer.coordinator:
            return self.leader
        if self.public is None:
            return None
        if self.visible_to is not None and viewer.volunteer_id not in self.visible_to:
            return None
        return self.public


class Subscription:
    def __init__(self, workday_id: str, viewer: Viewer, loop: asyncio.AbstractEventLoop, high_water: int):
        self.workday_id = workday_id
        self.viewer = viewer
        self.high_water = high_water
        self._loop = loop
        self._queue: asyncio.Queue[LiveEvent | None] = asyncio.Queue()
        self.ended = False

    def offer(self, event: LiveEvent | None) -> None:
        try:
            self._loop.call_soon_threadsafe(self._put, event)
        except RuntimeError:
            self.ended = True

    def _put(self, event: LiveEvent | None) -> None:
        if self.ended:
            return
        if event is None or self._queue.qsize() >= MAX_BACKLOG:
            self.ended = True
            self._queue.put_nowait(None)
            return
        self._queue.put_nowait(event)

    async def next(self) -> LiveEvent | None:
        return await self._queue.get()


@dataclass
class _Pump:
    dirty: bool = False
    last: float = -1e9
    task: asyncio.Task[None] | None = None


class LiveHub:
    def __init__(self, buffer_events: int = BUFFER_EVENTS):
        self._lock = threading.Lock()
        self._next_id = time.time_ns() // 1_000_000
        self.first_id = self._next_id + 1
        self._buffer_events = buffer_events
        self._buffers: dict[str, deque[LiveEvent]] = {}
        self._dropped_through: dict[str, int] = {}
        self._subs: dict[str, set[Subscription]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self.closed = False

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.closed = False

    @property
    def loop(self) -> asyncio.AbstractEventLoop | None:
        return self._loop

    def close(self) -> None:
        self.closed = True
        with self._lock:
            subs = [s for group in self._subs.values() for s in group]
        for sub in subs:
            sub.offer(None)

    @property
    def last_id(self) -> int:
        with self._lock:
            return self._next_id

    def publish(self, workday_id: str, type: str, data: dict[str, Any], public: dict[str, Any] | None = _SAME,
                visible_to: frozenset[str] | None = None, buffer: bool = True) -> LiveEvent:
        leader = dumps(data)
        public_json = leader if public is _SAME else (None if public is None else dumps(public))
        with self._lock:
            self._next_id += 1
            event = LiveEvent(self._next_id, workday_id, type, leader, public_json, visible_to)
            if buffer:
                queue = self._buffers.setdefault(workday_id, deque())
                queue.append(event)
                if len(queue) > self._buffer_events:
                    self._dropped_through[workday_id] = queue.popleft().id
            subs = list(self._subs.get(workday_id, ()))
        for sub in subs:
            sub.offer(event)
        return event

    def forget(self, workday_id: str) -> None:
        with self._lock:
            if workday_id in self._buffers:
                dropped = self._buffers.pop(workday_id)
                if dropped:
                    self._dropped_through[workday_id] = dropped[-1].id

    def subscribe(self, workday_id: str, viewer: Viewer) -> Subscription:
        loop = asyncio.get_running_loop()
        with self._lock:
            sub = Subscription(workday_id, viewer, loop, self._next_id)
            self._subs.setdefault(workday_id, set()).add(sub)
        if self.closed:
            sub.offer(None)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            group = self._subs.get(sub.workday_id)
            if group is not None:
                group.discard(sub)
                if not group:
                    del self._subs[sub.workday_id]

    def subscribers(self, workday_id: str) -> int:
        with self._lock:
            return len(self._subs.get(workday_id, ()))

    def missed_since(self, workday_id: str, last_id: int) -> list[LiveEvent] | None:
        with self._lock:
            if last_id < self.first_id - 1 or last_id > self._next_id:
                return None
            if last_id < self._dropped_through.get(workday_id, self.first_id - 1):
                return None
            return [e for e in self._buffers.get(workday_id, ()) if e.id > last_id]


class ProgressPump:
    def __init__(self, hub: LiveHub, compute: Callable[[str], None], interval_s: float = 1.0):
        self.hub = hub
        self.compute = compute
        self.interval_s = interval_s
        self._state: dict[str, _Pump] = {}

    def poke(self, workday_id: str) -> None:
        loop = self.hub.loop
        if loop is None or loop.is_closed() or self.hub.closed:
            return
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(self._poke, workday_id)

    def _poke(self, workday_id: str) -> None:
        state = self._state.setdefault(workday_id, _Pump())
        state.dirty = True
        if state.task is None:
            state.task = asyncio.get_running_loop().create_task(self._run(workday_id, state))

    async def _run(self, workday_id: str, state: _Pump) -> None:
        loop = asyncio.get_running_loop()
        try:
            while state.dirty and not self.hub.closed:
                delay = state.last + self.interval_s - loop.time()
                if delay > 0:
                    await asyncio.sleep(delay)
                state.dirty = False
                state.last = loop.time()
                try:
                    await asyncio.to_thread(self.compute, workday_id)
                except Exception:
                    log.exception("Progress for %s failed", workday_id)
        finally:
            state.task = None

    async def aclose(self) -> None:
        tasks = [s.task for s in self._state.values() if s.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def end_streams_on_exit_signals(hub: LiveHub) -> Callable[[], None]:
    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    loop = hub.loop
    previous: dict[int, Any] = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        handler = signal.getsignal(sig)
        if not callable(handler):
            continue
        previous[sig] = handler

        def chained(signum: int, frame: Any, handler: Callable[..., Any] = handler) -> None:
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(hub.close)
            handler(signum, frame)

        signal.signal(sig, chained)

    def restore() -> None:
        for sig, handler in previous.items():
            with contextlib.suppress(ValueError, TypeError):
                signal.signal(sig, handler)

    return restore
