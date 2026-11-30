from __future__ import annotations

import argparse
import io
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import astuple

import numpy as np

import sdm_common as C
from grid import Grid

import lidar_ept

CACHE = C.SDM_SOURCES / "lidar_town_2m.npz"
BATCH = 24
FETCH_THREADS = 4


def work_grid() -> Grid:
    return C.town_grid().padded(int(C.LIDAR_PAD_M / C.CELL_M))


def region():
    return C.zone().buffer(C.LIDAR_PAD_M)


_SESSION = None


def _session():
    global _SESSION
    if _SESSION is None:
        from fetch import session
        _SESSION = session()
    return _SESSION


def _download(url: str, key: str) -> bytes:
    last = None
    for attempt in range(6):
        try:
            r = _session().get(f"{url}/ept-data/{key}.laz", timeout=180)
            r.raise_for_status()
            return r.content
        except Exception as e:
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"EPT node {key}: {last!r}")


def _node_points(content: bytes, grid: Grid):
    import laspy
    las = laspy.read(io.BytesIO(content), laz_backend=laspy.LazBackend.Lazrs)
    cls = np.asarray(las.classification)
    keep = (cls != 7) & (cls != 18)
    withheld = getattr(las, "withheld", None)
    if withheld is not None:
        keep &= ~np.asarray(withheld, dtype=bool)
    if not keep.any():
        return None
    x, y = lidar_ept._from_ept.transform(np.asarray(las.x)[keep], np.asarray(las.y)[keep])
    z, cls = np.asarray(las.z)[keep], cls[keep]
    t = np.asarray(las.gps_time)[keep]
    idx = grid.index(x, y)
    inside = idx >= 0
    if not inside.any():
        return None
    return idx[inside], z[inside], cls[inside], t[inside]


def _reduce(idx, z, cls):
    order = np.argsort(idx, kind="stable")
    idx, z, cls = idx[order], z[order], cls[order]
    cells, start = np.unique(idx, return_index=True)
    ground = cls == lidar_ept.GROUND
    veg = np.isin(cls, lidar_ept.VEGETATION)
    return {
        "cells": cells.astype(np.int64),
        "point_count": np.diff(np.append(start, idx.size)).astype(np.int32),
        "ground_sum": np.add.reduceat(np.where(ground, z, 0.0), start),
        "ground_count": np.add.reduceat(ground.astype(np.int32), start),
        "veg_max_z": np.maximum.reduceat(np.where(veg, z, -np.inf), start).astype(np.float32),
        "building_count": np.add.reduceat((cls == lidar_ept.BUILDING).astype(np.int32), start),
    }


def _work(keys: list[str], grid_tuple: tuple, url: str) -> dict | None:
    grid = Grid(*grid_tuple)
    parts, gps = [], [np.inf, -np.inf]
    with ThreadPoolExecutor(FETCH_THREADS) as pool:
        for content in pool.map(lambda k: _download(url, k), keys):
            pts = _node_points(content, grid)
            if pts is None:
                continue
            idx, z, cls, t = pts
            parts.append((idx, z, cls))
            gps = [min(gps[0], float(t.min())), max(gps[1], float(t.max()))]
    if not parts:
        return None
    idx, z, cls = (np.concatenate(a) for a in zip(*parts))
    out = _reduce(idx, z, cls)
    out["gps"] = np.array(gps)
    out["points"] = int(idx.size)
    return out


def node_footprints(ept: lidar_ept.EPT, keys: list[str]):
    import shapely
    cube = ept.cube
    polys = []
    for key in keys:
        d, x, y, _ = map(int, key.split("-"))
        sx, sy = (cube[3] - cube[0]) / 2 ** d, (cube[4] - cube[1]) / 2 ** d
        x0, y0 = cube[0] + x * sx, cube[1] + y * sy
        xs, ys = lidar_ept._from_ept.transform([x0, x0 + sx, x0 + sx, x0], [y0, y0, y0 + sy, y0 + sy])
        polys.append(shapely.Polygon(zip(xs, ys)))
    return polys


def aggregate(refresh: bool = False, workers: int = 12) -> dict[str, np.ndarray]:
    grid = work_grid()
    key = np.array([grid.x0, grid.y0, grid.cell, grid.width, grid.height])
    if CACHE.exists() and not refresh:
        cached = dict(np.load(CACHE))
        if np.allclose(cached.pop("grid"), key):
            return cached

    import shapely
    ept = lidar_ept.EPT()
    xs, ys = lidar_ept._to_ept.transform(*zip(*[(grid.bounds[i], grid.bounds[j]) for i in (0, 2) for j in (1, 3)]))
    bbox = (min(xs) - 5, min(ys) - 5, max(xs) + 5, max(ys) + 5)
    keys = ept.nodes(bbox)
    reg = region()
    shapely.prepare(reg)
    feet = node_footprints(ept, keys)
    keys = [k for k, f in zip(keys, feet) if reg.intersects(f)]
    n_expected = sum(ept._hierarchy[k] for k in keys)
    print(f"lidar: {len(keys)} EPT nodes intersect the zone + {C.LIDAR_PAD_M:.0f} m "
          f"({n_expected / 1e9:.2f} billion points before clipping); {workers} workers", flush=True)

    n = grid.width * grid.height
    acc = {"ground_sum": np.zeros(n), "ground_count": np.zeros(n, np.int32),
           "veg_max_z": np.full(n, -np.inf, np.float32), "building_count": np.zeros(n, np.int32),
           "point_count": np.zeros(n, np.int32)}
    gps = [np.inf, -np.inf]
    batches = [keys[i:i + BATCH] for i in range(0, len(keys), BATCH)]
    t0, done, points = time.time(), 0, 0
    with ProcessPoolExecutor(workers, mp_context=C.SPAWN) as pool:
        futures = [pool.submit(_work, b, astuple(grid), ept.url) for b in batches]
        for fut in as_completed(futures):
            r = fut.result()
            done += 1
            if r is not None:
                c = r["cells"]
                acc["ground_sum"][c] += r["ground_sum"]
                acc["ground_count"][c] += r["ground_count"]
                acc["building_count"][c] += r["building_count"]
                acc["point_count"][c] += r["point_count"]
                acc["veg_max_z"][c] = np.maximum(acc["veg_max_z"][c], r["veg_max_z"])
                gps = [min(gps[0], r["gps"][0]), max(gps[1], r["gps"][1])]
                points += r["points"]
            if done % 100 == 0 or done == len(batches):
                el = time.time() - t0
                print(f"  {done}/{len(batches)} batches, {points / 1e6:.0f} M points, {el / 60:.1f} min "
                      f"(eta {el / done * (len(batches) - done) / 60:.1f} min)", flush=True)

    out = {k: v.reshape(grid.shape) for k, v in acc.items()}
    out["gps_range"] = np.array(gps)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez(CACHE, grid=key, **out)
    acquired = lidar_ept.acquisition_dates(out["gps_range"])
    C.record_source("lidar_town_2m", {
        "url": lidar_ept.EPT_URL, "nodes": len(keys), "points_in_grid": int(out["point_count"].sum()),
        "grid": C.clean(grid.sidecar()), "region": f"Lexington + {C.ZONE_BUFFER_M + C.LIDAR_PAD_M:.0f} m",
        "acquired": [d.isoformat() for d in acquired], "license": "Public domain (USGS 3DEP)",
        "fetched_at": C.now_iso(), "minutes": round((time.time() - t0) / 60, 1)})
    print(f"lidar: {int(out['point_count'].sum()) / 1e9:.3f} billion points aggregated in "
          f"{(time.time() - t0) / 60:.1f} min; acquired {acquired[0]}..{acquired[1]}", flush=True)
    return out


def fill_gaps(dtm: np.ndarray, grid: Grid, valid: np.ndarray) -> np.ndarray:
    from scipy import ndimage
    from scipy.interpolate import griddata
    known = np.isfinite(dtm)
    missing = ~known & valid
    if not missing.any():
        return dtm
    ring = ndimage.binary_dilation(missing, structure=np.ones((3, 3), bool), iterations=2) & known
    rr, cc = np.nonzero(ring)
    mr, mc = np.nonzero(missing)
    cx = lambda c: grid.x0 + (c + 0.5) * grid.cell
    cy = lambda r: grid.y0 - (r + 0.5) * grid.cell
    vals = griddata((cx(cc), cy(rr)), dtm[rr, cc], (cx(mc), cy(mr)), method="linear")
    out = dtm.copy()
    out[mr, mc] = vals
    still = missing & ~np.isfinite(out)
    if still.any():
        _, (ri, ci) = ndimage.distance_transform_edt(~known, return_indices=True)
        out[still] = dtm[ri[still], ci[still]]
    return out


def terrain_and_canopy(agg: dict[str, np.ndarray], grid: Grid, valid: np.ndarray) -> dict[str, np.ndarray]:
    from scipy import ndimage
    count = agg["ground_count"]
    dtm = np.where(count > 0, agg["ground_sum"] / np.maximum(count, 1), np.nan)
    dtm = fill_gaps(dtm, grid, valid)
    veg = agg["veg_max_z"].astype(np.float64)
    chm = np.where(np.isfinite(veg), veg - dtm, 0.0)
    chm = np.clip(np.nan_to_num(chm, nan=0.0), 0.0, lidar_ept.MAX_CANOPY_M)
    building = ndimage.binary_closing(agg["building_count"] >= lidar_ept.BUILDING_MIN_RETURNS, iterations=1)
    chm[building] = 0.0
    dtm[~valid] = np.nan
    return {"dtm_m": dtm.astype(np.float32), "canopy_height_m": chm.astype(np.float32),
            "building": building.astype(np.uint8)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    aggregate(a.refresh, a.workers)
