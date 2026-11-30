from __future__ import annotations

import datetime as dt
import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import laspy
import numpy as np
from pyproj import Transformer
from scipy import ndimage
from scipy.interpolate import griddata

from fetch import SESSION, record_source
from geo_common import SOURCES, now_iso
from grid import Grid

EPT_URL = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/MA_CentralEastern_1_2021"
GROUND, VEGETATION, BUILDING = 2, (3, 4, 5), 6
MAX_CANOPY_M = 50.0
BUILDING_MIN_RETURNS = 2
FETCH_WORKERS = 16
GPS_EPOCH = dt.datetime(1980, 1, 6, tzinfo=dt.timezone.utc)

_from_ept = Transformer.from_crs("EPSG:3857", "EPSG:26986", always_xy=True)
_to_ept = Transformer.from_crs("EPSG:26986", "EPSG:3857", always_xy=True)


class EPT:
    def __init__(self, url: str = EPT_URL):
        self.url = url
        self.meta = SESSION.get(f"{url}/ept.json", timeout=60).json()
        self.cube = self.meta["bounds"]
        self._hierarchy: dict[str, int] = {}
        self._loaded_pages: set[str] = set()

    def _count(self, key: str) -> int | None:
        if key not in self._hierarchy and key == "0-0-0-0":
            self._load_page(key)
        count = self._hierarchy.get(key)
        if count == -1:
            self._load_page(key)
            count = self._hierarchy[key]
        return count

    def _load_page(self, key: str) -> None:
        if key not in self._loaded_pages:
            page = SESSION.get(f"{self.url}/ept-hierarchy/{key}.json", timeout=60).json()
            self._hierarchy.update(page)
            self._loaded_pages.add(key)

    def nodes(self, bbox: tuple[float, float, float, float]) -> list[str]:
        out, stack = [], ["0-0-0-0"]
        while stack:
            key = stack.pop()
            count = self._count(key)
            if count is None:
                continue
            d, x, y, z = map(int, key.split("-"))
            size_x = (self.cube[3] - self.cube[0]) / 2 ** d
            size_y = (self.cube[4] - self.cube[1]) / 2 ** d
            nx0, ny0 = self.cube[0] + x * size_x, self.cube[1] + y * size_y
            if nx0 > bbox[2] or nx0 + size_x < bbox[0] or ny0 > bbox[3] or ny0 + size_y < bbox[1]:
                continue
            if count > 0:
                out.append(key)
            stack += [f"{d + 1}-{2 * x + i}-{2 * y + j}-{2 * z + k}"
                      for i in (0, 1) for j in (0, 1) for k in (0, 1)]
        return out

    def read(self, key: str) -> laspy.LasData:
        r = SESSION.get(f"{self.url}/ept-data/{key}.laz", timeout=120)
        r.raise_for_status()
        return laspy.read(io.BytesIO(r.content))


def aggregate(grid: Grid, cache: Path, refresh: bool = False) -> dict[str, np.ndarray]:
    key = np.array([grid.x0, grid.y0, grid.cell, grid.width, grid.height])
    if cache.exists() and not refresh:
        cached = dict(np.load(cache))
        if np.allclose(cached.pop("grid"), key):
            return cached

    n = grid.width * grid.height
    acc = {"ground_sum": np.zeros(n), "ground_count": np.zeros(n),
           "veg_max_z": np.full(n, -np.inf), "building_count": np.zeros(n),
           "point_count": np.zeros(n)}
    gps = [np.inf, -np.inf]

    xs, ys = _to_ept.transform(*zip(*[(grid.bounds[i], grid.bounds[j]) for i in (0, 2) for j in (1, 3)]))
    margin = 5.0
    bbox = (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
    ept = EPT()
    keys = ept.nodes(bbox)
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        for future in as_completed(pool.submit(ept.read, k) for k in keys):
            _accumulate(future.result(), grid, acc, gps)

    out = {k: v.reshape(grid.shape) for k, v in acc.items()}
    out["gps_range"] = np.array(gps)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, grid=key, **out)
    if SOURCES in cache.parents:
        record_source(f"lidar/{cache.stem}", {
            "url": EPT_URL, "nodes": len(keys), "points_in_grid": int(out["point_count"].sum()),
            "acquired": [d.isoformat() for d in acquisition_dates(out["gps_range"])],
            "license": "Public domain (USGS 3DEP)", "fetched_at": now_iso()})
    return out


def _accumulate(las: laspy.LasData, grid: Grid, acc: dict, gps: list) -> None:
    cls = np.asarray(las.classification)
    keep = cls != 7
    keep &= cls != 18
    withheld = getattr(las, "withheld", None)
    if withheld is not None:
        keep &= ~np.asarray(withheld, dtype=bool)
    if not keep.any():
        return
    x, y = _from_ept.transform(np.asarray(las.x)[keep], np.asarray(las.y)[keep])
    z, cls = np.asarray(las.z)[keep], cls[keep]
    idx = grid.index(x, y)
    inside = idx >= 0
    if not inside.any():
        return
    idx, z, cls = idx[inside], z[inside], cls[inside]
    n = acc["point_count"].size
    acc["point_count"] += np.bincount(idx, minlength=n)
    g = cls == GROUND
    acc["ground_sum"] += np.bincount(idx[g], weights=z[g], minlength=n)
    acc["ground_count"] += np.bincount(idx[g], minlength=n)
    v = np.isin(cls, VEGETATION)
    np.maximum.at(acc["veg_max_z"], idx[v], z[v])
    acc["building_count"] += np.bincount(idx[cls == BUILDING], minlength=n)
    t = np.asarray(las.gps_time)[keep][inside]
    gps[0], gps[1] = min(gps[0], float(t.min())), max(gps[1], float(t.max()))


def acquisition_dates(gps_range: np.ndarray) -> tuple[dt.date, dt.date]:
    return tuple((GPS_EPOCH + dt.timedelta(seconds=float(s) + 1e9)).date() for s in gps_range)


def terrain_and_canopy(agg: dict[str, np.ndarray], grid: Grid) -> dict[str, np.ndarray]:
    count = agg["ground_count"]
    dtm = np.where(count > 0, agg["ground_sum"] / np.maximum(count, 1), np.nan)
    dtm = _fill_gaps(dtm, grid)
    chm = np.where(np.isfinite(agg["veg_max_z"]), agg["veg_max_z"] - dtm, 0.0)
    chm = np.clip(chm, 0.0, MAX_CANOPY_M)
    building = ndimage.binary_closing(agg["building_count"] >= BUILDING_MIN_RETURNS, iterations=1)
    chm[building] = 0.0
    return {"dtm_m": dtm.astype(np.float32), "canopy_height_m": chm.astype(np.float32),
            "building": building.astype(np.uint8)}


def _fill_gaps(dtm: np.ndarray, grid: Grid) -> np.ndarray:
    missing = ~np.isfinite(dtm)
    if not missing.any():
        return dtm
    xs, ys = grid.centers()
    filled = dtm.copy()
    filled[missing] = griddata((xs[~missing], ys[~missing]), dtm[~missing],
                               (xs[missing], ys[missing]), method="linear")
    still = ~np.isfinite(filled)
    if still.any():
        _, (ri, ci) = ndimage.distance_transform_edt(still, return_indices=True)
        filled[still] = filled[ri[still], ci[still]]
    return filled
