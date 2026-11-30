from __future__ import annotations

from dataclasses import dataclass

from shapely import prepared
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

from ..db import PropertyRow
from ..geo import geometry_in_metres, to_metres


@dataclass(frozen=True)
class Placement:
    property_id: str | None
    name: str | None
    distance_m: float | None


@dataclass(frozen=True)
class _Area:
    id: str
    name: str
    shape: BaseGeometry
    inside: prepared.PreparedGeometry


class PropertyAssigner:
    def __init__(self, rows: list[PropertyRow], buffer_m: float):
        self.buffer_m = buffer_m
        self._areas = []
        for row in rows:
            shape = geometry_in_metres(row.geometry)
            self._areas.append(_Area(row.id, row.name, shape, prepared.prep(shape)))
        self.names = {a.id: a.name for a in self._areas}

    def place(self, lon: float, lat: float) -> Placement:
        x, y = to_metres(lon, lat)
        point = Point(x, y)
        best: tuple[float, _Area] | None = None
        for area in self._areas:
            if area.inside.contains(point):
                return Placement(area.id, area.name, 0.0)
            distance = area.shape.distance(point)
            if distance <= self.buffer_m and (best is None or distance < best[0]):
                best = (distance, area)
        if best is None:
            return Placement(None, None, None)
        return Placement(best[1].id, best[1].name, round(best[0], 1))
