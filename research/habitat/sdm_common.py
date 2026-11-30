from __future__ import annotations

import json
import multiprocessing
import sys
import time
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
GEODATA = REPO / "research/geodata"
if str(GEODATA) not in sys.path:
    sys.path.append(str(GEODATA))

import geopandas as gpd
import numpy as np

from geo_common import CRS_WORK, OUT, SOURCES, USER_AGENT, clean, now_iso
from grid import Grid

SDM_OUT = OUT / "habitat_sdm"
SDM_SOURCES = SDM_OUT / "sources"
STACK_DIR = SDM_OUT / "covariates"
TOWN_DIR = SDM_OUT / "town"
CV_DIR = SDM_OUT / "cv"
FIG_DIR = HERE / "figures"
HABITAT_DIR = OUT / "habitat"

SPAWN = multiprocessing.get_context("spawn")

DEMO_PROPERTY_IDS = ("turning-mill-pond",)

SPECIES = {"oriental_bittersweet": 64540, "burning_bush": 117433, "knotweed": 379255,
           "tree_of_heaven": 57278}
SPECIES_LABEL = {"oriental_bittersweet": "Oriental bittersweet", "burning_bush": "Burning bush",
                 "knotweed": "Knotweed", "tree_of_heaven": "Tree of heaven"}
TRACHEOPHYTA = 211194

CELL_M = 2.0
ZONE_BUFFER_M = 1000.0
LIDAR_PAD_M = 300.0
VECTOR_PAD_M = 1000.0

PAPER, INK, FOG = "#F4F1EA", "#1B1D1A", "#E3DFD4"
SPECIES_COLOR = {"oriental_bittersweet": "#E8762B", "burning_bush": "#C8102E",
                 "knotweed": "#8BAF3C", "tree_of_heaven": "#E3B23C"}
SPECIES_DEEP = {"oriental_bittersweet": "#7A3510", "burning_bush": "#5E0716",
                "knotweed": "#4F4220", "tree_of_heaven": "#A35E1F"}
CHART = {"text_secondary": "#585854"}


@lru_cache(maxsize=1)
def town_boundary():
    path = SOURCES / "arcgis" / "massgis_town_lexington.gpkg"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run research/geodata/build_town_boundary.py first")
    return gpd.read_file(path).to_crs(CRS_WORK).union_all()


@lru_cache(maxsize=1)
def zone():
    return town_boundary().buffer(ZONE_BUFFER_M)


@lru_cache(maxsize=1)
def town_grid() -> Grid:
    return Grid.covering(zone().bounds, CELL_M)


def zone_mask(grid: Grid | None = None) -> np.ndarray:
    from rasterio.features import rasterize
    grid = grid or town_grid()
    return rasterize([(zone(), 1)], out_shape=grid.shape, transform=grid.transform, fill=0,
                     dtype="uint8").astype(bool)


def demo_grid(pid: str) -> tuple[Grid, dict]:
    meta = json.loads((HABITAT_DIR / f"{pid}.json").read_text())
    g = Grid(meta["origin"][0], meta["origin"][1], meta["cell_m"], meta["width"], meta["height"])
    return g, meta


def window(outer: Grid, inner: Grid) -> tuple[slice, slice]:
    c0 = (inner.x0 - outer.x0) / outer.cell
    r0 = (outer.y0 - inner.y0) / outer.cell
    if abs(c0 - round(c0)) > 1e-6 or abs(r0 - round(r0)) > 1e-6 or inner.cell != outer.cell:
        raise ValueError("grids are not on the same lattice")
    c0, r0 = int(round(c0)), int(round(r0))
    if c0 < 0 or r0 < 0 or c0 + inner.width > outer.width or r0 + inner.height > outer.height:
        raise ValueError("inner grid is not inside the outer grid")
    return slice(r0, r0 + inner.height), slice(c0, c0 + inner.width)


def record_source(name: str, entry: dict) -> None:
    path = SDM_SOURCES / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    manifest[name] = clean(entry)
    SDM_SOURCES.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def load_band(name: str, mmap: bool = True) -> np.ndarray:
    path = STACK_DIR / f"{name}.npy"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run sdm_covariates.py first")
    return np.load(path, mmap_mode="r" if mmap else None)


class Timer:
    def __init__(self, label: str):
        self.label = label

    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, *exc):
        print(f"  [{self.label}: {time.time() - self.t0:.1f} s]", flush=True)
