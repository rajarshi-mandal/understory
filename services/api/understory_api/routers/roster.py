from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Request, Response

from ..contracts import ID_PATTERN, ErrorBody
from ..live.auth import require_coordinator
from ..live.deps import LiveDep
from ..live.schemas import Volunteer, VolunteerIn

router = APIRouter(prefix="/volunteers", tags=["coordinator"])

VolunteerId = Annotated[str, Path(pattern=ID_PATTERN, examples=["v-maya"])]
ERRORS = {401: {"model": ErrorBody}, 403: {"model": ErrorBody}, 404: {"model": ErrorBody}}


@router.get("", response_model=list[Volunteer], responses=ERRORS, summary="The roster, in the order it was built")
def list_volunteers(request: Request, live: LiveDep) -> list[dict[str, Any]]:
    require_coordinator(request, live.services.settings)
    return live.list_volunteers()


@router.get("/{volunteer_id}", response_model=Volunteer, responses=ERRORS, summary="One volunteer")
def get_volunteer(volunteer_id: VolunteerId, request: Request, live: LiveDep) -> dict[str, Any]:
    require_coordinator(request, live.services.settings)
    return live.get_volunteer(volunteer_id)


@router.put("/{volunteer_id}", response_model=Volunteer,
            responses={**ERRORS, 201: {"description": "Added to the roster (later PUTs answer 200)"}},
            summary="Add or update a volunteer: name, role, skills, color, active")
def put_volunteer(volunteer_id: VolunteerId, body: VolunteerIn, request: Request, response: Response,
                  live: LiveDep) -> dict[str, Any]:
    require_coordinator(request, live.services.settings)
    volunteer, created = live.put_volunteer(volunteer_id, body)
    response.status_code = 201 if created else 200
    return volunteer
