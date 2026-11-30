from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "data/processed/lexington"
SOURCES = OUT / "sources"
HABITAT_DIR = OUT / "habitat"
CONFIG_DIR = Path(__file__).resolve().parent / "config"

CRS_STORE = "EPSG:4326"
CRS_WORK = "EPSG:26986"
TOWN_NAME = "Lexington"
TOWN_ID = 155

DEMO_PROPERTY_IDS = ("turning-mill-pond",)

USER_AGENT = "understory-research"

COORD_DECIMALS = 7


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def round_coords(geom, decimals: int = COORD_DECIMALS):
    return shapely.set_precision(geom, 10 ** -decimals) if geom is not None else None


def write_geojson(gdf: gpd.GeoDataFrame, path: Path, id_field: str | None = "id",
                  metadata: dict | None = None) -> None:
    gdf = gdf.to_crs(CRS_STORE)
    features = []
    for row in gdf.itertuples(index=False):
        props = {k: clean(v) for k, v in row._asdict().items() if k != "geometry"}
        geom = round_coords(row.geometry)
        feature = {"type": "Feature"}
        if id_field:
            feature["id"] = props[id_field]
        feature["geometry"] = shapely.geometry.mapping(geom) if geom is not None else None
        feature["properties"] = props
        features.append(feature)
    fc = {"type": "FeatureCollection"}
    if metadata:
        fc["metadata"] = metadata
    fc["features"] = features
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def read_geojson(path: Path, crs: str = CRS_WORK) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(path)
    return gdf.to_crs(crs)


def write_json(obj, path: Path, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(obj), ensure_ascii=False, indent=indent, allow_nan=False) + "\n")


def clean(v):
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [clean(x) for x in v]
    if isinstance(v, np.ndarray):
        return clean(v.tolist())
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return None if math.isnan(v) else float(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


def load_properties(crs: str = CRS_WORK) -> gpd.GeoDataFrame:
    path = OUT / "properties.geojson"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run build_properties.py first")
    return read_geojson(path, crs)
