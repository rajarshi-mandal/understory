from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Path, Query, Request

from ..contracts import ID_PATTERN, ErrorBody
from ..errors import APIError
from ..live.auth import Viewer, client_key, is_coordinator, is_demo, require_coordinator, workday_viewer
from ..live.deps import LiveDep
from ..live.schemas import Workday, WorkdayCreate, WorkdayDetail, WorkdayReplan

router = APIRouter(prefix="/workdays", tags=["workdays"])

WorkdayId = Annotated[str, Path(pattern=ID_PATTERN, examples=["wd-20261017-3f9a1c"])]
JoinCode = Annotated[str, Path(pattern=r"^[0-9]{4,12}$", examples=["482913"])]
STATUSES = {"draft", "published", "live", "done"}
ERRORS = {401: {"model": ErrorBody}, 403: {"model": ErrorBody}, 404: {"model": ErrorBody},
          409: {"model": ErrorBody}, 422: {"model": ErrorBody}, 429: {"model": ErrorBody}, 503: {"model": ErrorBody}}


@router.post("", status_code=201, response_model=WorkdayDetail, responses=ERRORS,
             summary="Plan a workday for a crew from the roster (a draft, with its plan)")
async def create_workday(body: WorkdayCreate, request: Request, live: LiveDep) -> dict[str, Any]:
    require_coordinator(request, live.services.settings)
    return await live.create_workday(body, is_demo(request))


@router.get("", response_model=list[Workday], responses=ERRORS,
            summary="Workdays, soonest first; a phone passes its volunteer_id to get its assignments")
def list_workdays(
    request: Request,
    live: LiveDep,
    volunteer_id: Annotated[str | None, Query(pattern=ID_PATTERN, description="Only workdays this volunteer is on, "
                                              "each with their assignment")] = None,
    status: Annotated[str | None, Query(description="Comma-separated: draft,published,live,done")] = None,
    join_code: Annotated[str | None, Query(pattern=r"^[0-9]{4,12}$", description="The published or live workday "
                                           "with this code, in full (wrong codes are rate-limited)")] = None,
) -> list[dict[str, Any]]:
    statuses = [s.strip() for s in status.split(",") if s.strip()] if status else None
    unknown = sorted(set(statuses or []) - STATUSES)
    if unknown:
        raise APIError(422, "invalid_request", f"unknown status {unknown[0]!r}", [f"status: {s}" for s in unknown])
    if join_code is not None:
        row = _by_code(join_code, request, live)
        return [live.workday_json(row.id, volunteer_id)] if row is not None else []
    viewer = Viewer(coordinator=is_coordinator(request, live.services.settings))
    return live.list_workdays(viewer, volunteer_id, statuses)


def _by_code(code: str, request: Request, live: Any) -> Any:
    key = client_key(request)
    live.attempts.check(key)
    row = live.find_by_code(code)
    if row is None:
        live.attempts.fail(key)
    return row


@router.get("/by-code/{code}", response_model=WorkdayDetail, responses=ERRORS,
            summary="Join with a code: the published or live workday it opens, in full (wrong codes are rate-limited)")
def workday_by_code(
    code: JoinCode,
    request: Request,
    live: LiveDep,
    volunteer_id: Annotated[str | None, Query(pattern=ID_PATTERN, description="Fills in `assignment`")] = None,
) -> dict[str, Any]:
    row = _by_code(code, request, live)
    if row is None:
        raise APIError(404, "not_found", "No published or live workday has that join code")
    return live.detail(row.id, Viewer(coordinator=False, volunteer_id=volunteer_id), volunteer_id)


@router.get("/{workday_id}", response_model=WorkdayDetail, responses=ERRORS,
            summary="The workday with its plan, tasks, crew, and planned patches (and the requester's assignment)")
def get_workday(
    workday_id: WorkdayId,
    request: Request,
    live: LiveDep,
    volunteer_id: Annotated[str | None, Query(pattern=ID_PATTERN, description="Fills in `assignment`")] = None,
) -> dict[str, Any]:
    viewer = workday_viewer(request, live.services.settings, live.join_code(workday_id), volunteer_id, live.attempts)
    return live.detail(workday_id, viewer, volunteer_id)


@router.post("/{workday_id}/replan", response_model=WorkdayDetail, responses=ERRORS,
             summary="Run the planner again (after roster changes); optional fields change the draft first")
async def replan(workday_id: WorkdayId, request: Request, live: LiveDep,
                 body: Annotated[WorkdayReplan | None, Body()] = None) -> dict[str, Any]:
    require_coordinator(request, live.services.settings)
    return await live.replan(workday_id, body or WorkdayReplan(), is_demo(request))


@router.post("/{workday_id}/publish", response_model=WorkdayDetail, responses=ERRORS,
             summary="Publish: a TaskStatus per planned stop, and the join code")
def publish(workday_id: WorkdayId, request: Request, live: LiveDep) -> dict[str, Any]:
    require_coordinator(request, live.services.settings)
    return live.publish(workday_id, is_demo(request))
