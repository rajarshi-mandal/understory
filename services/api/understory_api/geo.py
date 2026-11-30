from __future__ import annotations

import threading
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

WORK_CRS = "EPSG:26986"
_local = threading.local()


def _transformers() -> tuple[Transformer, Transformer]:
    pair = getattr(_local, "pair", None)
    if pair is None:
        pair = (
            Transformer.from_crs("EPSG:4326", WORK_CRS, always_xy=True),
            Transformer.from_crs(WORK_CRS, "EPSG:4326", always_xy=True),
        )
        _local.pair = pair
    return pair


def to_metres(lon: Any, lat: Any) -> tuple[Any, Any]:
    return _transformers()[0].transform(lon, lat)


def to_lonlat(x: Any, y: Any) -> tuple[Any, Any]:
    return _transformers()[1].transform(x, y)


def geometry_in_metres(geojson: dict[str, Any]) -> BaseGeometry:
    forward = _transformers()[0]
    return shapely.transform(shape(geojson), lambda xy: np.column_stack(forward.transform(xy[:, 0], xy[:, 1])))


def grid_corners_lonlat(
    origin: tuple[float, float], cell_m: float, width: int, height: int
) -> list[tuple[float, float]]:
    x0, y0 = origin
    x1, y1 = x0 + width * cell_m, y0 - height * cell_m
    lon, lat = to_lonlat(np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1]))
    return [(round(float(a), 7), round(float(b), 7)) for a, b in zip(lon, lat, strict=True)]


def bbox_of_corners(corners: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    lons = [c[0] for c in corners]
    lats = [c[1] for c in corners]
    return min(lons), min(lats), max(lons), max(lats)


def bbox_of_geometry(geojson: dict[str, Any]) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = shape(geojson).bounds
    return float(minx), float(miny), float(maxx), float(maxy)
