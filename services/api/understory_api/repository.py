from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from shapely import prepared
from shapely.geometry import Point, shape

from .contracts import Patch, Visit
from .db import PatchRow, PropertyRow, VisitRow, utcnow


def as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def patch_document(patch: Patch) -> dict[str, Any]:
    return patch.model_dump(mode="json", exclude_unset=True)


def patch_from_row(row: PatchRow) -> Patch:
    return Patch.model_validate(row.document)


def patch_json(patch: Patch) -> dict[str, Any]:
    return patch.model_dump(mode="json")


def patch_feature(patch: Patch) -> dict[str, Any]:
    properties = patch_json(patch)
    geometry = properties.pop("geometry")
    return {"type": "Feature", "id": patch.id, "geometry": geometry, "properties": properties}


def upsert_patch_row(existing: PatchRow | None, patch: Patch, origin: str) -> PatchRow:
    lon, lat = patch.representative_lonlat()
    values = {
        "property_id": patch.property_id,
        "species": patch.species,
        "status": patch.status,
        "source": patch.source,
        "observed_at": as_utc(patch.observed_at),
        "lon": lon,
        "lat": lat,
        "document": patch_document(patch),
    }
    if existing is None:
        return PatchRow(id=patch.id, origin=origin, **values)
    for key, value in values.items():
        setattr(existing, key, value)
    existing.updated_at = utcnow()
    return existing


def upsert_visit_row(existing: VisitRow | None, visit: Visit) -> VisitRow:
    values = {
        "patch_id": visit.patch_id,
        "at": as_utc(visit.at),
        "action": visit.action,
        "effort_person_min": visit.effort_person_min,
        "document": visit.model_dump(mode="json", exclude_unset=True),
    }
    if existing is None:
        return VisitRow(id=visit.id, **values)
    for key, value in values.items():
        setattr(existing, key, value)
    existing.updated_at = utcnow()
    return existing


def visit_json(row: VisitRow) -> dict[str, Any]:
    return Visit.model_validate(row.document).model_dump(mode="json")


class PropertyLocator:
    def __init__(self, rows: list[PropertyRow]):
        self._polygons = [(row.id, prepared.prep(shape(row.geometry)), row) for row in rows]

    def locate(self, lon: float, lat: float) -> str | None:
        point = Point(lon, lat)
        for property_id, polygon, row in self._polygons:
            if row.min_lon <= lon <= row.max_lon and row.min_lat <= lat <= row.max_lat and polygon.contains(point):
                return property_id
        return None
