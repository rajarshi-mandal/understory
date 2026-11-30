from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import make_url
from sqlmodel import Session, select

from . import __version__
from .db import PropertyRow, create_tables, make_engine
from .demo import DemoSessionMiddleware, DemoSessions, add_demo_roster, write_snapshot
from .errors import install_error_handlers
from .fieldimport.places import PropertyAssigner
from .fieldimport.service import ImportService
from .fieldimport.vision import Vision, make_vision
from .forecast import ForecastService
from .habitat import HabitatStore
from .photos import PhotoStore
from .planner_client import PlannerClient
from .planning import PlanningService
from .repository import PropertyLocator
from .routers import demo as demo_router
from .routers import field, imports, layers, live, model, reminders, roster, system, workdays
from .seed import seed_database
from .services import RegionalStore, Services
from .settings import Settings
from .simulation import Simulator
from .task_policy import TaskPolicy
from .trails import TrailNetwork

log = logging.getLogger("understory_api")

DESCRIPTION = """
The backend for *Understory Field* (iOS) and the *website*.

* Field sync saves the patches, visits, and photos recorded on a phone through idempotent `PUT` requests, keyed by ids
  the phone generates.
* Layers serve the conservation properties, trails, iNaturalist occurrences, and the regional spotted-lanternfly
  forecast.
* The forecast runs the C++ spread simulator (`core/sim`) on a property's 2 m habitat grid.
* Planning values candidate removal tasks with the simulator, routes them with the Timefold planner
  (`services/planner`), and re-evaluates the plan jointly against three greedy baselines.
* Imports group a session's photos into plants, take the steward's review, and commit the result as Patch records and
  a labels file.
* Workdays cover the coordinator's roster, planning and publishing a workday to phones, task check-offs, opt-in location
  sharing, messages to the lead steward, a Server-Sent Events stream for the live view, and automatic reminders.

Errors are `{"error", "message", "problems"}`. Coordinates are WGS84, areas are in square meters, and effort is in
person-minutes.
"""

DOCS_CSS = """
.swagger-ui .info .title small { display: none; }
.swagger-ui .markdown code, .swagger-ui .renderedMarkdown code, .swagger-ui .info a { color: #55a; }
.swagger-ui .info a:hover { color: #337; }
"""


def configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)


def build_services(settings: Settings, vision: Vision | None = None) -> Services:
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    if settings.demo_sessions and not settings.database_url.startswith("sqlite"):
        raise RuntimeError("Demo sessions copy SQLite files: unset DATABASE_URL or UNDERSTORY_DEMO_SESSIONS")
    engine = make_engine(settings.database_url, routed=settings.demo_sessions)
    create_tables(engine)
    photos = PhotoStore(settings.photos_dir)
    seed_report = seed_database(engine, settings, photos)
    demo = None
    if settings.demo_sessions:
        snapshot = settings.demo_snapshot_path or settings.demo_dir / "snapshot.db"
        if settings.demo_snapshot_path is None:
            write_snapshot(Path(str(make_url(settings.database_url).database)), snapshot)
            add_demo_roster(snapshot)
        demo = DemoSessions(snapshot, settings.demo_dir / "sessions", settings.demo_idle_hours,
                            settings.demo_max_sessions)
    with Session(engine) as session:
        property_rows = list(session.exec(select(PropertyRow)).all())
    locator = PropertyLocator(property_rows)
    habitat = HabitatStore(settings.lexington_dir, settings.habitat_source)
    trails = TrailNetwork.load(settings.lexington_dir / "trail_graph.json")
    simulator = Simulator(workers=settings.sim_workers)
    planner = PlannerClient(settings.planner_url)
    policy = TaskPolicy.load(settings.task_policy_path)
    planning = PlanningService(simulator, habitat, trails, policy, planner,
                               value_sims=settings.value_sims, eval_sims=settings.eval_sims)
    return Services(
        settings=settings, engine=engine, photos=photos, habitat=habitat, trails=trails, simulator=simulator,
        forecasts=ForecastService(simulator, habitat, settings.cache_dir, policy), planning=planning, planner=planner,
        locator=locator, regional=RegionalStore(settings.regional_dir), seed_report=seed_report, demo=demo,
        imports=ImportService(settings, engine, vision or make_vision(settings),
                              PropertyAssigner(property_rows, settings.property_buffer_m)),
    )


def name_forms_after_endpoints(app: FastAPI) -> None:
    generate = app.openapi

    def relink(node: Any, refs: dict[str, str]) -> None:
        if isinstance(node, dict):
            if node.get("$ref") in refs:
                node["$ref"] = refs[node["$ref"]]
            for value in node.values():
                relink(value, refs)
        elif isinstance(node, list):
            for value in node:
                relink(value, refs)

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            spec = generate()
            schemas = spec["components"]["schemas"]
            refs = {}
            for route in iter_route_contexts(app.routes):
                if isinstance(route.original_route, APIRoute) and f"Body_{route.unique_id}" in schemas:
                    name = route.name.title().replace("_", "") + "Form"
                    schemas[name] = {**schemas.pop(f"Body_{route.unique_id}"), "title": name}
                    refs[f"#/components/schemas/Body_{route.unique_id}"] = f"#/components/schemas/{name}"
            spec["components"]["schemas"] = dict(sorted(schemas.items()))
            relink(spec, refs)
        return app.openapi_schema

    app.openapi = openapi


def create_app(settings: Settings | None = None, vision: Vision | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        services = build_services(settings, vision)
        app.state.services = services
        if services.imports is not None:
            services.imports.start()
        log.info("Understory API %s: database %s, planner %s, seed %s", __version__,
                 services.engine.url.render_as_string(hide_password=True), settings.planner_url, services.seed_report)
        if settings.warm_cache:
            services.warm_up()
        try:
            yield
        finally:
            if services.imports is not None:
                services.imports.close()
            await services.planner.aclose()
            services.simulator.close()
            services.engine.dispose()

    app = FastAPI(title="Understory API", version=__version__, description=DESCRIPTION, lifespan=lifespan,
                  docs_url=None)

    @app.get("/docs", include_in_schema=False)
    async def docs(request: Request) -> HTMLResponse:
        page = get_swagger_ui_html(openapi_url=request.scope.get("root_path", "").rstrip("/") + "/openapi.json",
                                   title=f"{app.title} - Swagger UI")
        return HTMLResponse(bytes(page.body).decode().replace("</head>", f"<style>{DOCS_CSS}</style></head>", 1))

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    if settings.demo_sessions:
        app.add_middleware(DemoSessionMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "PUT", "POST"],
                       allow_headers=["*"])
    install_error_handlers(app)
    for router in (system.router, layers.router, field.router, model.router, imports.router, demo_router.router):
        app.include_router(router)
    for router in (roster.router, workdays.router, live.router, reminders.router):
        app.include_router(router)
    name_forms_after_endpoints(app)
    return app


app = create_app()
