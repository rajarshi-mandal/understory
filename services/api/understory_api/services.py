from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from .contracts import DEFAULT_SEED, Patch
from .db import PatchRow
from .demo import DemoSessions
from .fieldimport.service import ImportService
from .forecast import ForecastService
from .habitat import HabitatStore
from .photos import PhotoStore
from .planner_client import PlannerClient
from .planning import PlanningService
from .repository import PropertyLocator, patch_from_row
from .settings import Settings
from .simulation import Simulator
from .trails import TrailNetwork

log = logging.getLogger(__name__)


class RegionalStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[int, bytes, Any]] = {}

    def load(self, filename: str) -> tuple[bytes, Any] | None:
        path = self.directory / filename
        if not path.exists():
            return None
        mtime = path.stat().st_mtime_ns
        with self._lock:
            cached = self._cache.get(filename)
            if cached is not None and cached[0] == mtime:
                return cached[1], cached[2]
        raw = path.read_bytes()
        parsed = json.loads(raw)
        with self._lock:
            self._cache[filename] = (mtime, raw, parsed)
        return raw, parsed


@dataclass
class Services:
    settings: Settings
    engine: Engine
    photos: PhotoStore
    habitat: HabitatStore
    trails: TrailNetwork | None
    simulator: Simulator
    forecasts: ForecastService
    planning: PlanningService
    planner: PlannerClient
    locator: PropertyLocator
    regional: RegionalStore
    seed_report: dict[str, Any] = field(default_factory=dict)
    imports: ImportService | None = None
    demo: DemoSessions | None = None

    def patches_by_property(self, property_ids: list[str]) -> dict[str, list[Patch]]:
        with Session(self.engine) as session:
            rows = session.exec(select(PatchRow).where(col(PatchRow.property_id).in_(property_ids))).all()
        grouped: dict[str, list[Patch]] = {pid: [] for pid in property_ids}
        for row in rows:
            grouped[row.property_id].append(patch_from_row(row))
        return grouped

    def warm_up(self) -> None:
        def run() -> None:
            for pid in self.habitat.property_ids():
                try:
                    patches = self.patches_by_property([pid])[pid]
                    if any(p.status == "active" for p in patches):
                        self.planning.warm(pid, patches, DEFAULT_SEED)
                        log.info("Warmed patch values and baseline replicates for %s", pid)
                except Exception:
                    log.exception("Warm-up failed for %s", pid)

        threading.Thread(target=run, name="warm-up", daemon=True).start()


def get_services(request: Request) -> Services:
    return request.app.state.services


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.services.engine) as session:
        yield session


ServicesDep = Annotated[Services, Depends(get_services)]
SessionDep = Annotated[Session, Depends(get_session)]
