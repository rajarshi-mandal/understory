from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from sqlmodel import SQLModel

from ..errors import APIError
from ..services import Services
from .hub import LiveHub, end_streams_on_exit_signals
from .models import LIVE_TABLES
from .reminders import ReminderRules, ReminderService
from .service import LiveService

log = logging.getLogger("understory_api.live")


@asynccontextmanager
async def live_lifespan(app: FastAPI) -> AsyncIterator[None]:
    services: Services = app.state.services
    SQLModel.metadata.create_all(services.engine, tables=[model.__table__ for model in LIVE_TABLES])
    hub = LiveHub()
    hub.bind(asyncio.get_running_loop())
    rules = ReminderRules.load(services.settings.reminder_rules)
    live = LiveService(services, hub, ReminderService(services.engine, rules))
    app.state.live = live
    live.start_sweeper()
    restore_signals = end_streams_on_exit_signals(hub)
    if services.settings.coordinator_key is None:
        log.warning("UNDERSTORY_COORDINATOR_KEY is unset: coordinator routes are open. Fine on a trusted network; "
                    "set it before exposing the API through a tunnel.")
    try:
        yield
    finally:
        restore_signals()
        await live.aclose()


def get_live(request: Request) -> LiveService:
    live = getattr(request.app.state, "live", None)
    if live is None:
        raise APIError(503, "unavailable", "The live workday service has not started")
    return live


LiveDep = Annotated[LiveService, Depends(get_live)]
