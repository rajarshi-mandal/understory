from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func
from sqlmodel import Session, col, select

from ..contracts import Feature, FeatureCollection
from ..db import OccurrenceRow, PatchRow, PropertyRow, TrailPropertyLink, TrailRow
from ..errors import APIError, not_found
from ..services import Services, ServicesDep, SessionDep

router = APIRouter(tags=["layers"])

GEOJSON = "application/geo+json"


class GeoJSONResponse(JSONResponse):
    media_type = GEOJSON


def _collection(features: list[dict[str, Any]], **metadata: Any) -> GeoJSONResponse:
    body: dict[str, Any] = {"type": "FeatureCollection", "features": features}
    if metadata:
        body["metadata"] = metadata
    return GeoJSONResponse(body)


def _counts(session: Session, column: Any, table: Any, key: Any) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(dict)
    statement = select(key, column, func.count()).select_from(table).where(key.is_not(None)).group_by(key, column)
    rows = session.exec(statement)
    for owner, value, n in rows:
        out[owner][value or "unknown"] = n
    return out


def _property_feature(row: PropertyRow, services: Services, counts: dict[str, dict[str, dict[str, int]]],
                      include_geometry: bool = True) -> dict[str, Any]:
    habitat = services.habitat.source_for(row.id)
    trails = services.trails
    properties = {
        **row.properties,
        "patch_counts": counts["species"].get(row.id, {}),
        "patch_status_counts": counts["status"].get(row.id, {}),
        "occurrence_counts": counts["occurrences"].get(row.id, {}),
        "habitat_source": habitat,
        "learned_habitat_available": services.habitat.sdm_available(row.id),
        "forecast_available": habitat is not None,
        "default_trailhead": trails.default_trailhead(row.id) if trails else None,
        "trailhead_node_ids": trails.index.get(row.id, {}).get("trailhead_node_ids", []) if trails else [],
    }
    return {"type": "Feature", "id": row.id, "geometry": row.geometry if include_geometry else None,
            "properties": properties}


def _all_counts(session: Session) -> dict[str, dict[str, dict[str, int]]]:
    return {
        "species": _counts(session, PatchRow.species, PatchRow, col(PatchRow.property_id)),
        "status": _counts(session, PatchRow.status, PatchRow, col(PatchRow.property_id)),
        "occurrences": _counts(session, OccurrenceRow.species, OccurrenceRow, col(OccurrenceRow.property_id)),
    }


@router.get("/properties", response_class=GeoJSONResponse, responses={200: {"model": FeatureCollection}},
            summary="Conservation properties, with patch and occurrence counts by species")
def list_properties(
    session: SessionDep,
    services: ServicesDep,
    include_geometry: Annotated[bool, Query(description="false omits the polygons (a lightweight list)")] = True,
) -> GeoJSONResponse:
    rows = session.exec(select(PropertyRow)).all()
    rows = sorted(rows, key=lambda r: (not r.properties.get("demo", False), r.name))
    counts = _all_counts(session)
    return _collection([_property_feature(r, services, counts, include_geometry) for r in rows])


@router.get("/properties/{property_id}", response_class=GeoJSONResponse, responses={200: {"model": Feature}},
            summary="One property as a GeoJSON Feature, with patch counts by species")
def get_property(property_id: str, session: SessionDep, services: ServicesDep) -> GeoJSONResponse:
    row = session.get(PropertyRow, property_id)
    if row is None:
        raise not_found("property", property_id)
    return GeoJSONResponse(_property_feature(row, services, _all_counts(session)))


@router.get("/trails", response_class=GeoJSONResponse, responses={200: {"model": FeatureCollection}},
            summary="Trail segments (all, or those serving one property)")
def list_trails(session: SessionDep, property_id: str | None = None) -> GeoJSONResponse:
    statement = select(TrailRow)
    if property_id is not None:
        if session.get(PropertyRow, property_id) is None:
            raise not_found("property", property_id)
        statement = statement.join(TrailPropertyLink, col(TrailPropertyLink.trail_id) == col(TrailRow.id)).where(
            TrailPropertyLink.property_id == property_id)
    rows = session.exec(statement.order_by(col(TrailRow.id))).all()
    return _collection([{"type": "Feature", "id": r.id, "geometry": r.geometry, "properties": r.properties}
                        for r in rows])


def _parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(v) for v in bbox.split(","))
    except ValueError as error:
        raise APIError(422, "invalid_request", "bbox must be west,south,east,north in degrees") from error
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise APIError(422, "invalid_request", "bbox must satisfy west < east and south < north, in degrees")
    return west, south, east, north


@router.get("/occurrences", response_class=GeoJSONResponse, responses={200: {"model": FeatureCollection}},
            summary="iNaturalist records of target species (read-only layer)")
def list_occurrences(
    session: SessionDep,
    species: Annotated[str | None, Query(description="Comma-separated keys, e.g. knotweed,burning_bush")] = None,
    bbox: Annotated[str | None, Query(description="west,south,east,north (WGS84 degrees)")] = None,
    property_id: str | None = None,
) -> GeoJSONResponse:
    statement = select(OccurrenceRow)
    if species:
        keys = [s.strip() for s in species.split(",") if s.strip()]
        statement = statement.where(col(OccurrenceRow.species).in_(keys))
    if bbox:
        west, south, east, north = _parse_bbox(bbox)
        statement = statement.where(OccurrenceRow.lon >= west, OccurrenceRow.lon <= east,
                                    OccurrenceRow.lat >= south, OccurrenceRow.lat <= north)
    if property_id:
        statement = statement.where(OccurrenceRow.property_id == property_id)
    rows = session.exec(statement.order_by(col(OccurrenceRow.id))).all()
    return _collection([
        {"type": "Feature", "id": r.id, "geometry": {"type": "Point", "coordinates": [r.lon, r.lat]},
         "properties": r.properties}
        for r in rows
    ])


def _regional(services: Services, filename: str) -> tuple[bytes, Any]:
    loaded = services.regional.load(filename)
    if loaded is None:
        raise APIError(503, "unavailable", f"{filename} has not been built; run research/invasion/run_pipeline.sh")
    return loaded


@router.get("/regional/towns", response_class=GeoJSONResponse, responses={200: {"model": FeatureCollection}},
            summary="Spotted lanternfly arrival forecast for all 351 Massachusetts towns (RegionalTown features)")
def regional_towns(
    services: ServicesDep,
    ma05_only: Annotated[bool, Query(description="Only the 23 municipalities of congressional district MA-05")] = False,
) -> Response:
    raw, parsed = _regional(services, "towns_forecast.geojson")
    if not ma05_only:
        return Response(raw, media_type=GEOJSON)
    features = [f for f in parsed["features"] if f["properties"].get("ma05")]
    return GeoJSONResponse({**parsed, "features": features})


@router.get("/regional/history", summary="Infested towns, new listings, and iNaturalist sightings by year, 2020-2026")
def regional_history(services: ServicesDep) -> Response:
    raw, _ = _regional(services, "towns_by_year.json")
    return Response(raw, media_type="application/json")
