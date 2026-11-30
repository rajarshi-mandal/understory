from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer
import shapely
from shapely.geometry import Point, shape

from common import LEX, PLANT_SPECIES, SCENARIO_LABEL, rel

TO_26986 = Transformer.from_crs("EPSG:4326", "EPSG:26986", always_xy=True)

SHORT = {"wright-farm": "wf", "turning-mill-pond": "tmp", "hayden-woods": "hw"}

DEFAULT_CONFIG = {
    "density_per_ha": 4.0,
    "species_share": None,
    "occurrence_buffer_m": 100.0,
    "dedupe_radius_m": 10.0,
    "min_gap_m": 2.0,
    "suitability_power": 1.0,
    "include_needs_id": True,
    "size": {
        "oriental_bittersweet": {"median_m2": 30.0, "sigma_log": 1.0},
        "burning_bush": {"median_m2": 12.0, "sigma_log": 0.9},
        "knotweed": {"median_m2": 25.0, "sigma_log": 1.0},
        "tree_of_heaven": {"median_m2": 20.0, "sigma_log": 0.9},
    },
    "min_m2": 4.0,
    "max_m2": 400.0,
    "max_attempts": 400,
}


def load_geojson(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def property_polygon(pid: str):
    for f in load_geojson(LEX / "properties.geojson")["features"]:
        if f["properties"]["id"] == pid:
            return shapely.transform(shape(f["geometry"]), lambda xy: np.column_stack(TO_26986.transform(xy[:, 0], xy[:, 1])))
    raise KeyError(pid)


def grid_spec(pid: str) -> dict:
    side = json.loads((LEX / "habitat" / f"{pid}.json").read_text())
    return {"origin": tuple(side["origin"]), "cell_m": side["cell_m"], "width": side["width"], "height": side["height"]}


def placement_suitability(pid: str) -> tuple[dict[str, np.ndarray], str]:
    sdm = LEX / "habitat_sdm" / f"{pid}.npz"
    if sdm.exists():
        z = np.load(sdm)
        if all(f"suit_{s}" in z for s in PLANT_SPECIES):
            return {s: np.nan_to_num(z[f"suit_{s}"].astype(np.float64), nan=0.0).clip(0, 1) for s in PLANT_SPECIES}, rel(sdm)
    rules = LEX / "habitat" / f"{pid}.npz"
    z = np.load(rules)
    return {s: z[f"suitability_{s}"].astype(np.float64).clip(0, 1) for s in PLANT_SPECIES}, rel(rules)


def property_context(pid: str) -> dict:
    z = np.load(LEX / "habitat" / f"{pid}.npz")
    suit, suit_source = placement_suitability(pid)
    return {
        "pid": pid,
        "polygon": property_polygon(pid),
        "grid": grid_spec(pid),
        "in_property": z["in_property"] > 0,
        "open_water": z["water_wetland"] == 2,
        "building": z["building"] > 0,
        "suitability": suit,
        "suitability_source": suit_source,
    }


def in_grid(grid: dict, x: float, y: float, margin_m: float = 0.0) -> bool:
    x0, y0 = grid["origin"]
    w, h = grid["width"] * grid["cell_m"], grid["height"] * grid["cell_m"]
    return x0 + margin_m <= x <= x0 + w - margin_m and y0 - h + margin_m <= y <= y0 - margin_m


def draw_area(rng: np.random.Generator, species: str, cfg: dict) -> float:
    spec = cfg["size"][species]
    for _ in range(1000):
        a = float(np.exp(np.log(spec["median_m2"]) + spec["sigma_log"] * rng.standard_normal()))
        if cfg["min_m2"] <= a <= cfg["max_m2"]:
            return round(a, 1)
    return float(spec["median_m2"])


def fit_size_distribution(fc: dict, min_count: int = 10) -> dict:
    by_species: dict[str, list[float]] = {}
    for f in fc["features"]:
        p = f["properties"]
        if p.get("area_m2") and not p.get("area_imputed") and p.get("species") in PLANT_SPECIES:
            by_species.setdefault(p["species"], []).append(float(p["area_m2"]))
    fitted = {}
    for s, areas in by_species.items():
        if len(areas) >= min_count:
            logs = np.log(areas)
            fitted[s] = {"median_m2": float(np.exp(logs.mean())), "sigma_log": float(logs.std(ddof=1)), "n": len(areas)}
    return fitted


def load_patch_map(path: Path, pid: str, cfg: dict | None = None, seed: int = 0, impute: str = "draw") -> dict:
    cfg = copy.deepcopy(cfg or DEFAULT_CONFIG)
    fc = load_geojson(path)
    fitted = fit_size_distribution(fc)
    cfg["size"].update({s: {"median_m2": v["median_m2"], "sigma_log": v["sigma_log"]} for s, v in fitted.items()})
    ctx = property_context(pid)
    rng = np.random.default_rng([seed, 7])
    out = []
    for f in fc["features"]:
        p = dict(f["properties"])
        if p.get("status") == "cleared" or p.get("species") not in PLANT_SPECIES or p.get("forecast") is False:
            continue
        geom = shape(f["geometry"])
        c = geom.centroid if geom.geom_type != "Point" else geom
        x, y = TO_26986.transform(c.x, c.y)
        if not in_grid(ctx["grid"], x, y, margin_m=4.0):
            continue
        inside = ctx["polygon"].contains(Point(x, y)) or p.get("property_id") == pid
        p["removable"] = bool(inside and p.get("status", "active") == "active")
        p["area_imputed"] = p.get("area_m2") is None
        if p["area_imputed"] and impute == "draw":
            p["area_m2"] = draw_area(rng, p["species"], cfg)
        p.setdefault("simulated", False)
        p.setdefault("origin", p.get("source", "field"))
        p["property_id"] = pid
        out.append({"type": "Feature", "id": p["id"], "geometry": f["geometry"], "properties": p})
    return {"type": "FeatureCollection",
            "metadata": {"label": "field map" if not any(f["properties"]["simulated"] for f in out) else SCENARIO_LABEL,
                         "property_id": pid, "scenario_id": f"{SHORT.get(pid, pid)}-map", "source_path": rel(path),
                         "size_fitted": fitted, "config": cfg},
            "features": out}
