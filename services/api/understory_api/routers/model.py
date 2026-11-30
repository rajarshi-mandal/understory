from __future__ import annotations

import asyncio

from fastapi import APIRouter
from sqlmodel import Session, col, select

from ..contracts import ErrorBody, LocalForecastRequest, LocalForecastResponse, PlanRequest, PlanResponse, utc_today
from ..db import PropertyRow
from ..errors import APIError
from ..services import Services, ServicesDep

router = APIRouter(tags=["models"])

ERRORS = {404: {"model": ErrorBody}, 422: {"model": ErrorBody}, 503: {"model": ErrorBody}}


def _missing_properties(services: Services, property_ids: list[str]) -> list[str]:
    with Session(services.engine) as session:
        found = set(session.exec(select(PropertyRow.id).where(col(PropertyRow.id).in_(property_ids))).all())
    return [pid for pid in property_ids if pid not in found]


@router.post(
    "/forecast/local", response_model=LocalForecastResponse, responses=ERRORS,
    summary="Probability-of-invasion maps, invaded area with 90% interval, and each patch's prevented area",
)
def forecast_local(request: LocalForecastRequest, services: ServicesDep) -> LocalForecastResponse:
    patches = services.patches_by_property([request.property_id])[request.property_id]
    return services.forecasts.forecast(request, patches, base_year=utc_today().year)


@router.post(
    "/plan", response_model=PlanResponse, responses={**ERRORS, 502: {"model": ErrorBody}},
    summary="Plan a volunteer workday that prevents the most future spread",
)
async def plan(request: PlanRequest, services: ServicesDep) -> PlanResponse:
    missing = await asyncio.to_thread(_missing_properties, services, request.property_ids)
    if missing:
        raise APIError(404, "not_found", "Unknown property ids", [f"no property {pid!r}" for pid in missing])
    patches = await asyncio.to_thread(services.patches_by_property, request.property_ids)
    return await services.planning.plan(request, patches)
