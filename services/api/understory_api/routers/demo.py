from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
import threading
from argparse import Namespace
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ..demo import session_id
from ..demo_crew import DEMO_LEADER
from ..errors import APIError
from ..live.auth import require_coordinator
from ..services import ServicesDep

log = logging.getLogger(__name__)
router = APIRouter(prefix="/demo", tags=["demo"])

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "replay_workday.py"
MAX_REPLAYS = 6
_replays: dict[str | None, threading.Thread] = {}
_lock = threading.Lock()
_module: ModuleType | None = None


def replay_module() -> ModuleType:
    global _module
    if _module is None:
        spec = importlib.util.spec_from_file_location("replay_workday", SCRIPT)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"cannot load {SCRIPT}")
        module = importlib.util.module_from_spec(spec)
        sys.modules["replay_workday"] = module
        spec.loader.exec_module(module)
        _module = module
    return _module


class DemoWorkdayBody(BaseModel):
    property_id: str = Field(default="turning-mill-pond", pattern=r"^[a-z0-9-]{1,64}$")
    hours: float = Field(default=1.5, gt=0, le=6)
    speed: float = Field(default=60.0, ge=1, le=2000, description="Time compression of the walk")


@router.post("/workday", summary="Plan, publish, and start a demo workday, then walk its crew through it")
async def demo_workday(request: Request, services: ServicesDep, body: DemoWorkdayBody | None = None) -> dict[str, Any]:
    settings = services.settings
    require_coordinator(request, settings)
    if services.demo is None:
        raise APIError(404, "not_found", "Demo workdays run on the public demo only (UNDERSTORY_DEMO_SESSIONS)")
    body = body or DemoWorkdayBody()
    session = session_id(request.scope) if services.demo is not None else None
    with _lock:
        running = {key: thread for key, thread in _replays.items() if thread.is_alive()}
        _replays.clear()
        _replays.update(running)
        if session in running:
            raise APIError(409, "demo_running", "A demo workday is already on the trails in this tab")
        if len(running) >= MAX_REPLAYS:
            raise APIError(429, "demo_busy", "Too many demo workdays are running; try again in a few minutes")

    module = replay_module()
    client = httpx.Client(base_url=settings.self_url, timeout=60,
                          headers={"X-Demo-Session": session} if session else None)
    api = module.Api(client, settings.coordinator_key)
    now = datetime.now(ZoneInfo("America/New_York"))
    args = Namespace(demo_patches=False, properties=body.property_id, crew=None, leader=DEMO_LEADER,
                     date=now.date().isoformat(), start_time=f"{now.hour:02d}:{now.minute - now.minute % 5:02d}",
                     hours=body.hours)
    try:
        workday_id = await asyncio.to_thread(module.setup, api, args)
    except BaseException as error:
        client.close()
        log.warning("Demo workday setup failed: %s", error)
        raise APIError(502, "demo_failed", f"The demo workday could not be set up: {error}") from None

    def walk() -> None:
        try:
            module.replay(api, workday_id, body.speed, set(), tick_s=min(1.0, 30.0 / body.speed), end=True)
        except BaseException as error:
            log.warning("Demo replay of %s stopped: %s", workday_id, error)
        finally:
            client.close()

    thread = threading.Thread(target=walk, name=f"demo-replay-{workday_id}", daemon=True)
    with _lock:
        _replays[session] = thread
    thread.start()
    return {"workday_id": workday_id, "speed": body.speed}
