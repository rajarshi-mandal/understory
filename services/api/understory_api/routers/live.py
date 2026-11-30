from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import AwareDatetime

from ..contracts import ID_PATTERN, ErrorBody
from ..live.auth import Viewer, is_demo, require_coordinator, workday_viewer
from ..live.deps import LiveDep, get_live, live_lifespan
from ..live.hub import dumps
from ..live.schemas import (
    LocationPing,
    LocationReceipt,
    Message,
    MessageIn,
    Progress,
    ReadIn,
    Sharing,
    SharingIn,
    TaskStatus,
    TaskUpdate,
    WorkdayDetail,
)
from ..live.service import LiveService

router = APIRouter(prefix="/workdays", tags=["live"], lifespan=live_lifespan)

WorkdayId = Annotated[str, Path(pattern=ID_PATTERN, examples=["wd-20261017-3f9a1c"])]
PatchId = Annotated[str, Path(pattern=ID_PATTERN, examples=["field-2026-09-06-knotweed-1"])]
MessageId = Annotated[str, Path(pattern=ID_PATTERN, examples=["msg-3f9a1c2b7d10"])]
ERRORS = {401: {"model": ErrorBody}, 403: {"model": ErrorBody}, 404: {"model": ErrorBody},
          409: {"model": ErrorBody}, 422: {"model": ErrorBody}, 429: {"model": ErrorBody}}
RETRY_MS = 3000


def crew_viewer(workday_id: WorkdayId, request: Request, live: LiveDep,
                volunteer_id: Annotated[str | None, Query(pattern=ID_PATTERN)] = None) -> Viewer:
    return workday_viewer(request, live.services.settings, live.join_code(workday_id), volunteer_id, live.attempts)


CrewViewer = Annotated[Viewer, Depends(crew_viewer)]


def _leader(workday_id: str, request: Request, live: LiveService) -> None:
    live.join_code(workday_id)
    require_coordinator(request, live.services.settings)


@router.post("/{workday_id}/start", response_model=WorkdayDetail, responses=ERRORS,
             summary="Leader: open the live window (tasks, locations)")
def start(workday_id: WorkdayId, request: Request, live: LiveDep) -> dict[str, Any]:
    _leader(workday_id, request, live)
    return live.start(workday_id, is_demo(request))


@router.post("/{workday_id}/end", response_model=WorkdayDetail, responses=ERRORS,
             summary="Leader: close it; aggregates are stored, then every raw ping is deleted")
def end(workday_id: WorkdayId, request: Request, live: LiveDep) -> dict[str, Any]:
    _leader(workday_id, request, live)
    return live.end(workday_id, is_demo(request))


@router.put("/{workday_id}/tasks/{patch_id}", response_model=TaskStatus, responses=ERRORS,
            summary="Check a task off (or undo); `done` also records a Visit and updates the patch")
def update_task(workday_id: WorkdayId, patch_id: PatchId, body: TaskUpdate, request: Request, live: LiveDep,
                viewer: CrewViewer) -> dict[str, Any]:
    return live.update_task(workday_id, patch_id, body, viewer, is_demo(request))


@router.put("/{workday_id}/sharing", response_model=Sharing, responses=ERRORS,
            summary="A volunteer opts in to (or out of) sharing their location with the leader")
def set_sharing(workday_id: WorkdayId, body: SharingIn, request: Request, live: LiveDep,
                viewer: CrewViewer) -> dict[str, Any]:
    return live.set_sharing(workday_id, body, is_demo(request))


@router.post("/{workday_id}/locations", response_model=LocationReceipt, responses={**ERRORS, 413: {"model": ErrorBody}},
             summary="A batch of location pings: only while live, only from volunteers who opted in")
def post_locations(workday_id: WorkdayId, pings: list[LocationPing], request: Request, live: LiveDep,
                   viewer: CrewViewer) -> dict[str, Any]:
    return live.ingest_locations(workday_id, pings, is_demo(request))


@router.get("/{workday_id}/messages", response_model=list[Message], responses=ERRORS,
            summary="Messages, oldest first: the leader sees all; a volunteer (volunteer_id) sees their own threads "
                    "and the leader's broadcasts")
def list_messages(workday_id: WorkdayId, live: LiveDep, viewer: CrewViewer,
                  since: Annotated[AwareDatetime | None, Query(description="Only messages after this time")] = None,
                  ) -> list[dict[str, Any]]:
    return live.list_messages(workday_id, viewer, since)


@router.post("/{workday_id}/messages", response_model=Message,
             responses={**ERRORS, 201: {"description": "Sent"}, 200: {"description": "Already sent (same client id)"}},
             summary="Send a message (to_id null: the leader's channel); photos go through PUT /photos/{id}.jpg")
def post_message(workday_id: WorkdayId, body: MessageIn, request: Request, response: Response, live: LiveDep,
                 viewer: CrewViewer) -> dict[str, Any]:
    message, created = live.post_message(workday_id, body, is_demo(request))
    response.status_code = 201 if created else 200
    return message


@router.post("/{workday_id}/messages/{message_id}/read", response_model=Message, responses=ERRORS,
             summary="Read receipt")
def mark_read(workday_id: WorkdayId, message_id: MessageId, body: ReadIn, live: LiveDep,
              viewer: CrewViewer) -> dict[str, Any]:
    return live.mark_read(workday_id, message_id, body.volunteer_id, viewer)


@router.get("/{workday_id}/progress", response_model=Progress, responses=ERRORS,
            summary="A Progress snapshot (positions only for the leader and coordinator)")
def progress(workday_id: WorkdayId, live: LiveDep, viewer: CrewViewer) -> dict[str, Any]:
    return live.progress(workday_id, viewer)


def stream_viewer(
    workday_id: WorkdayId,
    request: Request,
    live: Annotated[LiveService, Depends(get_live)],
    role: Annotated[Literal["leader"] | None, Query(description="leader: locations and every message (needs the "
                                                    "key)")] = None,
    volunteer_id: Annotated[str | None, Query(pattern=ID_PATTERN, description="The crew member listening")] = None,
) -> Viewer:
    if role == "leader":
        _leader(workday_id, request, live)
        return Viewer(coordinator=True)
    workday_viewer(request, live.services.settings, live.join_code(workday_id), volunteer_id, live.attempts)
    return Viewer(coordinator=False, volunteer_id=volunteer_id)


def _event(type: str, data: str, event_id: int | None = None) -> ServerSentEvent:
    return ServerSentEvent(event=type, raw_data=data, id=None if event_id is None else str(event_id))


@router.get("/{workday_id}/events", response_class=EventSourceResponse, responses=ERRORS,
            summary="Server-Sent Events: workday, task, location (leader only), message, progress (≤ 1/s)")
async def events(
    workday_id: WorkdayId,
    live: LiveDep,
    viewer: Annotated[Viewer, Depends(stream_viewer)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    resume_from: Annotated[str | None, Query(alias="last_event_id", description="For clients that can't set "
                                             "Last-Event-ID")] = None,
) -> AsyncIterator[ServerSentEvent]:
    hub = live.hub
    subscription = hub.subscribe(workday_id, viewer)
    try:
        yield ServerSentEvent(comment="understory live", retry=RETRY_MS)
        resume = (last_event_id or resume_from or "").strip()
        missed = hub.missed_since(workday_id, int(resume)) if resume.isdigit() else None
        if missed is None:
            snapshot = await asyncio.to_thread(live.snapshot, workday_id, viewer)
            for i, (type, data) in enumerate(snapshot):
                yield _event(type, dumps(data), subscription.high_water if i == len(snapshot) - 1 else None)
        else:
            for event in missed:
                payload = event.payload_for(viewer)
                if event.id <= subscription.high_water and payload is not None:
                    yield _event(event.type, payload, event.id)
            for type, data in await asyncio.to_thread(live.resume_extras, workday_id, viewer):
                yield _event(type, dumps(data))
        while True:
            event = await subscription.next()
            if event is None:
                return
            if event.id <= subscription.high_water:
                continue
            payload = event.payload_for(viewer)
            if payload is not None:
                yield _event(event.type, payload, event.id)
    finally:
        hub.unsubscribe(subscription)
