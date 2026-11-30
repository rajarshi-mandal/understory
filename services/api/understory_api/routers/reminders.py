from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request

from ..contracts import ErrorBody
from ..errors import APIError
from ..live.auth import CODE_HEADER, is_coordinator, require_coordinator, workday_viewer
from ..live.deps import LiveDep
from ..live.schemas import Reminder, ReminderUpdate

router = APIRouter(prefix="/reminders", tags=["coordinator"])

ReminderId = Annotated[str, Path(pattern=r"^rem:[A-Za-z0-9._:-]{1,200}$",
                                 examples=["rem:fruiting:demo-wf-bittersweet-01:2026"])]
STATUSES = {"open", "done", "dismissed"}
ERRORS = {401: {"model": ErrorBody}, 403: {"model": ErrorBody}, 404: {"model": ErrorBody},
          422: {"model": ErrorBody}}


@router.get("", response_model=list[Reminder], responses={**ERRORS, 429: {"model": ErrorBody}},
            summary="Follow-ups due, soonest first (re-derived from the current patches and visits on every call). "
                    "The key sees all; a crew member's X-Workday-Code sees those at that workday's properties")
async def list_reminders(
    request: Request,
    live: LiveDep,
    property_id: str | None = None,
    status: Annotated[str | None, Query(description="Comma-separated: open,done,dismissed")] = None,
) -> list[dict[str, Any]]:
    settings = live.services.settings
    within: list[str] | None = None
    code = request.headers.get(CODE_HEADER, "").strip()
    if code and not is_coordinator(request, settings):
        workday = await asyncio.to_thread(live.find_by_code, code)
        workday_viewer(request, settings, workday.join_code if workday else None, limiter=live.attempts)
        within = list(workday.property_ids)
    else:
        require_coordinator(request, settings)
    statuses = [s.strip() for s in status.split(",") if s.strip()] if status else None
    if statuses and set(statuses) - STATUSES:
        raise APIError(422, "invalid_request", f"status must be among {sorted(STATUSES)}")
    return await asyncio.to_thread(live.reminders.list, property_id, statuses, within)


@router.put("/{reminder_id}", response_model=Reminder, responses=ERRORS, summary="Mark done, dismiss, or reopen")
async def update_reminder(reminder_id: ReminderId, body: ReminderUpdate, request: Request,
                          live: LiveDep) -> dict[str, Any]:
    require_coordinator(request, live.services.settings)
    return await asyncio.to_thread(live.reminders.update, reminder_id, body.status)
