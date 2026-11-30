from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from .db import CURRENT_DATABASE, make_engine

log = logging.getLogger(__name__)

SESSION_HEADER = "x-demo-session"
SESSION_PARAM = "demo_session"
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SWEEP_EVERY_S = 300.0


def write_snapshot(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with sqlite3.connect(str(source)) as src, sqlite3.connect(str(tmp)) as dst:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
    tmp.replace(target)


def add_demo_roster(snapshot: Path) -> int:
    from sqlmodel import Session, select

    from .demo_crew import DEMO_ROSTER
    from .live.models import VolunteerRow
    from .live.service import PALETTE

    engine = make_engine(f"sqlite:///{snapshot}")
    try:
        with Session(engine) as session:
            if session.exec(select(VolunteerRow)).first() is not None:
                return 0
            for i, person in enumerate(DEMO_ROSTER):
                session.add(VolunteerRow(id=person["id"], name=person["name"], role=person["role"],
                                         skills=list(person["skills"]), color=PALETTE[i % len(PALETTE)]))
            session.commit()
    finally:
        engine.dispose()
    with sqlite3.connect(str(snapshot)) as db:
        db.execute("PRAGMA journal_mode=DELETE")
    return len(DEMO_ROSTER)


class DemoSessions:
    def __init__(self, snapshot: Path, directory: Path, idle_hours: float, max_sessions: int):
        self.snapshot = snapshot
        self.directory = directory
        self.idle_s = idle_hours * 3600.0
        self.max_sessions = max_sessions
        self._lock = threading.Lock()
        self._last_sweep = 0.0
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob("*.db*"):
            stale.unlink(missing_ok=True)

    def database(self, session_id: str) -> Path:
        path = self.directory / f"{session_id}.db"
        with self._lock:
            if path.exists():
                os.utime(path)
            else:
                tmp = path.with_name(path.name + ".tmp")
                with sqlite3.connect(str(self.snapshot)) as src, sqlite3.connect(str(tmp)) as dst:
                    src.backup(dst)
                tmp.replace(path)
                log.info("Demo session %s… started from the snapshot", session_id[:6])
            if time.monotonic() - self._last_sweep > SWEEP_EVERY_S:
                self._last_sweep = time.monotonic()
                self._sweep(keep=path)
        return path

    def sessions(self) -> int:
        return sum(1 for _ in self.directory.glob("*.db"))

    def _sweep(self, keep: Path) -> None:
        files = sorted(self.directory.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        cutoff = time.time() - self.idle_s
        for rank, path in enumerate(files):
            if path != keep and (rank >= self.max_sessions or path.stat().st_mtime < cutoff):
                for part in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
                    part.unlink(missing_ok=True)
                shutil.rmtree(path.with_suffix(""), ignore_errors=True)


def session_id(scope: dict[str, Any]) -> str | None:
    for name, value in scope.get("headers") or ():
        if name == SESSION_HEADER.encode():
            candidate = value.decode("latin-1")
            return candidate if SESSION_ID.fullmatch(candidate) else None
    query = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
    candidate = (query.get(SESSION_PARAM) or [None])[0]
    return candidate if candidate and SESSION_ID.fullmatch(candidate) else None


class DemoSessionMiddleware:
    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        sessions: DemoSessions | None = None
        if scope["type"] == "http" and "app" in scope:
            sessions = getattr(getattr(scope["app"].state, "services", None), "demo", None)
        sid = session_id(scope) if sessions is not None else None
        if sessions is None or sid is None:
            await self.app(scope, receive, send)
            return
        token = CURRENT_DATABASE.set(await asyncio.to_thread(sessions.database, sid))
        try:
            await self.app(scope, receive, send)
        finally:
            CURRENT_DATABASE.reset(token)
