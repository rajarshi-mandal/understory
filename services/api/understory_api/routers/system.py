from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from .. import __version__
from ..db import OccurrenceRow, PatchRow, PhotoRow, PropertyRow, TrailRow, VisitRow
from ..habitat import SIMULATED_SPECIES
from ..services import ServicesDep

router = APIRouter(tags=["system"])

TABLES = [("properties", PropertyRow), ("trails", TrailRow), ("occurrences", OccurrenceRow), ("patches", PatchRow),
          ("visits", VisitRow), ("photos", PhotoRow)]


def _counts(engine: Engine) -> dict[str, int]:
    with Session(engine) as session:
        return {name: session.exec(select(func.count()).select_from(table)).one() for name, table in TABLES}


@router.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"service": "understory-api", "version": __version__, "docs": "/docs", "openapi": "/openapi.json"}


@router.get("/health", summary="Liveness, data counts, and the planner's status")
async def health(services: ServicesDep) -> dict[str, Any]:
    counts, planner = await asyncio.gather(asyncio.to_thread(_counts, services.engine), services.planner.health())
    habitat_ids = services.habitat.property_ids()
    return {
        "status": "ok",
        "service": "understory-api",
        "version": __version__,
        "commit": services.settings.commit,
        "database": services.engine.dialect.name,
        "counts": counts,
        "planner": planner,
        "simulator": {
            "species": list(SIMULATED_SPECIES),
            "habitat_source": services.habitat.source,
            "habitat_properties": habitat_ids,
            "learned_habitat_properties": [p for p in habitat_ids if services.habitat.sdm_available(p)],
        },
        "trail_graph": services.trails is not None,
        "seed": services.seed_report,
        "demo_sessions": None if services.demo is None else services.demo.sessions(),
    }
