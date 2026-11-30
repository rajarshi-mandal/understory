from __future__ import annotations

import pickle

import numpy as np
import pandas as pd
from rasterio.io import MemoryFile
from rasterio.shutil import copy as rio_copy

import sdm_common as C
import sdm_data as D
import sdm_gbm as G

CHUNK_ROWS = 400


def load_models(species: str) -> dict:
    with open(C.CV_DIR / f"models_{species}.pkl", "rb") as f:
        return pickle.load(f)


def predict_town(species_models: dict) -> dict[str, np.ndarray]:
    tg = C.town_grid()
    zone = C.load_band("zone").astype(bool)
    out = {s: np.full(tg.shape, np.nan, np.float32) for s in species_models}
    needed = sorted(set(D.COVARIATES))
    bands = {n: C.load_band(n) for n in needed}
    for r0 in range(0, tg.height, CHUNK_ROWS):
        r1 = min(r0 + CHUNK_ROWS, tg.height)
        zr, zc = np.nonzero(zone[r0:r1])
        if zr.size == 0:
            continue
        df = pd.DataFrame({n: np.asarray(bands[n][r0:r1])[zr, zc] for n in needed})
        df["landcover"] = D.landcover_group(df["landcover"].to_numpy())
        X, Xg = D.model_matrix(df), G.matrix(df)
        for s, m in species_models.items():
            me, gb = m["maxent"].cloglog(X), m["gbm"].cloglog(Xg)
            out[s][r0 + zr, zc] = 0.5 * (me + gb)
        print(f"  rows {r1}/{tg.height}", end="\r", flush=True)
    print()
    blocked = (C.load_band("building") == 1) | (C.load_band("open_water") == 1)
    for s in out:
        out[s][blocked & zone] = 0.0
    return out


def write_cog(path, arr: np.ndarray, grid, description: str, tags: dict) -> None:
    profile = dict(driver="GTiff", width=grid.width, height=grid.height, count=1, dtype="float32",
                   crs=C.CRS_WORK, transform=grid.transform, nodata=np.nan)
    with MemoryFile() as mem:
        with mem.open(**profile) as tmp:
            tmp.write(arr.astype(np.float32), 1)
            tmp.set_band_description(1, description)
            tmp.update_tags(**{k: str(v) for k, v in tags.items()})
        with mem.open() as src:
            rio_copy(src, path, driver="COG", COMPRESS="DEFLATE", PREDICTOR="YES", BLOCKSIZE=512,
                     OVERVIEWS="AUTO", OVERVIEW_RESAMPLING="AVERAGE")


def write_property(pid: str, town: dict) -> None:
    tg = C.town_grid()
    g, hmeta = C.demo_grid(pid)
    rs, cs = C.window(tg, g)
    bands = {f"suit_{s}": town[s][rs, cs].astype(np.float32) for s in C.SPECIES}
    for name, a in bands.items():
        if not np.isfinite(a).all() or a.min() < 0 or a.max() > 1:
            raise AssertionError(f"{pid}: {name} not finite in [0, 1]")
    stem = C.SDM_OUT / pid
    np.savez_compressed(stem.with_suffix(".npz"), **bands)


def run() -> None:
    models = {s: load_models(s) for s in C.SPECIES}
    with C.Timer("town-wide prediction"):
        town = predict_town(models)
    tg = C.town_grid()
    C.TOWN_DIR.mkdir(parents=True, exist_ok=True)
    for s in C.SPECIES:
        arr = town[s]
        write_cog(C.TOWN_DIR / f"suit_{s}.tif", arr, tg, f"suit_{s}",
                  {"species": s, "model": "ensemble mean of MaxEnt (maxnet) and monotone boosted trees, cloglog",
                   "mask": "0 on lidar roofs and open-water polygons; nodata outside Lexington + 1 km",
                   "model_card": "../model_card.json"})
    for pid in C.DEMO_PROPERTY_IDS:
        write_property(pid, town)


if __name__ == "__main__":
    run()
