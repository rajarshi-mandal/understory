from __future__ import annotations

import geopandas as gpd
import numpy as np
import shapely
from rasterio.features import rasterize
from scipy import ndimage

import habitat_rules
import lidar_ept
import osm_layers
from fetch import arcgis_layer, bbox_query, osm_lines, overpass
from geo_common import (CRS_WORK, DEMO_PROPERTY_IDS, HABITAT_DIR, OUT, SOURCES, load_properties,
                        now_iso, write_json)
from grid import Grid

CELL_M = 2.0
BUFFER_M = 200.0
LIDAR_PAD_CELLS = 30
VECTOR_PAD_M = 500.0
MAX_DISTANCE_M = 1000.0
TREE_HEIGHT_M = 5.0
COVER_RADIUS_M = 10.0
FOREST_MIN_COVER = 0.5
FOREST_MIN_GAP_M2 = 400.0
FOREST_MIN_PATCH_M2 = 500.0

MASSGIS = "https://arcgisserver.digital.mass.gov/arcgisserver/rest/services/AGOL"
LAYERS = {
    "wetlands": f"{MASSGIS}/DEP_Wetlands_FieldMaps/FeatureServer/1",
    "lakes": f"{MASSGIS}/Massachusetts_Water_Features_NoLabels/FeatureServer/6",
    "streams": f"{MASSGIS}/Massachusetts_Water_Features_NoLabels/FeatureServer/5",
    "landcover": f"{MASSGIS}/LandCoverLandUse2016/FeatureServer/0",
}
OPEN_WATER_CODES = {"OW", "BB-OW"}
NON_ROAD_SERVICE = {"driveway", "parking_aisle", "drive-through"}

BAND_INFO = {
    "canopy_height_m": ("float32", "m",
                        "Canopy height model (max vegetation return - DTM), USGS 3DEP 2021 lidar"),
    "canopy_cover": ("float32", "fraction",
                     f"Share of cells within {COVER_RADIUS_M:.0f} m with canopy >= {TREE_HEIGHT_M:.0f} m"),
    "forest": ("uint8", "0/1", "Forest: canopy_cover >= 0.5, gaps < 400 m2 filled, patches < 500 m2 removed"),
    "dist_forest_edge_m": ("float32", "m", "Distance to the forest/non-forest boundary (either side)"),
    "water_wetland": ("uint8", "class",
                      "0 upland, 1 vegetated wetland (MassDEP), 2 open water or stream (MassGIS hydrography)"),
    "dist_water_m": ("float32", "m", "Distance to open water or a stream channel"),
    "landcover": ("uint8", "code", "MassGIS Land Cover/Land Use 2016 COVERCODE (C-CAP); see landcover_classes"),
    "building": ("uint8", "0/1", "Building (>= 2 lidar class-6 returns per cell)"),
    "dist_building_m": ("float32", "m", "Distance to an OpenStreetMap building footprint"),
    "dist_trail_m": ("float32", "m", "Distance to a trail (trails.geojson)"),
    "dist_road_m": ("float32", "m", "Distance to an OpenStreetMap road (driveways and parking aisles excluded)"),
    "dtm_m": ("float32", "m NAVD88", "Bare-earth elevation (mean ground return, gaps interpolated)"),
    "in_property": ("uint8", "0/1", "Cell centre inside the property polygon"),
    **{f"suitability_{s}": ("float32", "0-1", f"Habitat suitability for {s} (habitat_rules.{s})")
       for s in habitat_rules.SPECIES},
}


def distance_m(features: np.ndarray, cell: float) -> np.ndarray:
    if not features.any():
        return np.full(features.shape, MAX_DISTANCE_M, dtype=np.float32)
    d = ndimage.distance_transform_edt(~features, sampling=cell)
    return np.minimum(d, MAX_DISTANCE_M).astype(np.float32)


def burn(geoms, grid: Grid, all_touched: bool = False) -> np.ndarray:
    shapes = [(g, 1) for g in geoms if g is not None and not g.is_empty]
    if not shapes:
        return np.zeros(grid.shape, dtype=np.uint8)
    return rasterize(shapes, out_shape=grid.shape, transform=grid.transform, fill=0,
                     all_touched=all_touched, dtype="uint8")


def disk(radius_cells: int) -> np.ndarray:
    r = np.arange(-radius_cells, radius_cells + 1)
    return (r[:, None] ** 2 + r[None, :] ** 2) <= radius_cells ** 2


def drop_small(mask: np.ndarray, min_cells: int) -> np.ndarray:
    labels, _ = ndimage.label(mask)
    sizes = np.bincount(labels.ravel())
    keep = sizes >= min_cells
    keep[0] = False
    return keep[labels]


def lidar_bands(pid: str, grid: Grid, refresh: bool) -> dict[str, np.ndarray]:
    lgrid = grid.padded(LIDAR_PAD_CELLS)
    agg = lidar_ept.aggregate(lgrid, SOURCES / "lidar" / f"{pid}_2m.npz", refresh)
    surf = lidar_ept.terrain_and_canopy(agg, lgrid)
    chm = surf["canopy_height_m"]
    tree = chm >= TREE_HEIGHT_M
    kernel = disk(int(COVER_RADIUS_M / grid.cell))
    cover = ndimage.convolve(tree.astype(np.float32), kernel / kernel.sum(), mode="nearest")
    forest = cover >= FOREST_MIN_COVER
    forest = ~drop_small(~forest, int(FOREST_MIN_GAP_M2 / grid.cell ** 2))
    forest = drop_small(forest, int(FOREST_MIN_PATCH_M2 / grid.cell ** 2))
    edge = np.where(forest, ndimage.distance_transform_edt(forest, sampling=grid.cell),
                    ndimage.distance_transform_edt(~forest, sampling=grid.cell))
    bands = {"canopy_height_m": chm, "canopy_cover": np.clip(cover, 0, 1),
             "forest": forest.astype(np.uint8),
             "dist_forest_edge_m": np.minimum(edge, MAX_DISTANCE_M).astype(np.float32),
             "building": surf["building"], "dtm_m": surf["dtm_m"]}
    out = {k: lgrid.crop(v, grid) for k, v in bands.items()}
    out["_acquired"] = lidar_ept.acquisition_dates(agg["gps_range"])
    return out


def vector_bands(pid: str, prop_geom, grid: Grid, trails: gpd.GeoDataFrame, refresh: bool) -> dict:
    vgrid = grid.padded(int(VECTOR_PAD_M / grid.cell))
    env = vgrid.bounds
    wet = arcgis_layer(f"massdep_wetlands_{pid}", LAYERS["wetlands"], envelope=env, refresh=refresh)
    lakes = arcgis_layer(f"massgis_lakes_{pid}", LAYERS["lakes"], envelope=env, refresh=refresh)
    streams = arcgis_layer(f"massgis_streams_{pid}", LAYERS["streams"], envelope=env, refresh=refresh)
    lclu = arcgis_layer(f"massgis_lclu2016_{pid}", LAYERS["landcover"], envelope=grid.bounds, refresh=refresh)

    is_water = wet["IT_VALC"].isin(OPEN_WATER_CODES) if len(wet) else np.zeros(0, dtype=bool)
    water = (burn(wet.geometry[is_water], vgrid) | burn(lakes.geometry, vgrid)
             | burn(streams.geometry, vgrid, all_touched=True)).astype(bool)
    wetland = burn(wet.geometry[~is_water], vgrid).astype(bool)
    water_wetland = np.where(water, 2, np.where(wetland, 1, 0)).astype(np.uint8)

    roads = osm_layers.roads(refresh)
    service = roads["tags"].map(lambda t: t.get("service"))
    roads = roads[~service.isin(NON_ROAD_SERVICE)]
    buildings = osm_buildings(refresh)
    clip = shapely.box(*env)

    def distance_to(lines: gpd.GeoDataFrame) -> np.ndarray:
        present = burn(lines.geometry[lines.intersects(clip)], vgrid, all_touched=True).astype(bool)
        return distance_m(present, grid.cell)

    bands = {
        "water_wetland": water_wetland,
        "dist_water_m": distance_m(water, grid.cell),
        "dist_trail_m": distance_to(trails),
        "dist_road_m": distance_to(roads),
        "dist_building_m": distance_to(buildings),
    }
    out = {k: vgrid.crop(v, grid) for k, v in bands.items()}
    out["landcover"] = _burn_values(lclu.geometry, lclu["COVERCODE"], grid)
    out["in_property"] = burn([prop_geom], grid)
    return out


def _burn_values(geoms, values, grid: Grid) -> np.ndarray:
    shapes = [(g, int(v)) for g, v in zip(geoms, values) if g is not None and not g.is_empty]
    if not shapes:
        return np.zeros(grid.shape, dtype=np.uint8)
    return rasterize(shapes, out_shape=grid.shape, transform=grid.transform, fill=0, dtype="uint8")


def osm_buildings(refresh: bool) -> gpd.GeoDataFrame:
    query = f'[out:json][timeout:240];way["building"]({bbox_query(osm_layers.OSM_BBOX)});out geom;'
    lines = osm_lines(overpass("buildings", query, refresh=refresh))
    polys = [shapely.Polygon(g.coords) if g.is_closed and len(g.coords) >= 4 else g for g in lines.geometry]
    return gpd.GeoDataFrame(geometry=polys, crs=CRS_WORK)


def build_property(prop, trails: gpd.GeoDataFrame, refresh: bool = False) -> dict:
    pid, geom = prop["id"], prop["geometry"]
    grid = Grid.covering(geom.buffer(BUFFER_M).bounds, CELL_M)
    bands = {**lidar_bands(pid, grid, refresh), **vector_bands(pid, geom, grid, trails, refresh)}
    acquired = bands.pop("_acquired")
    for species, s in habitat_rules.suitability(bands).items():
        bands[f"suitability_{species}"] = s
    bands = {name: bands[name].astype(BAND_INFO[name][0]) for name in BAND_INFO}

    HABITAT_DIR.mkdir(parents=True, exist_ok=True)
    stem = HABITAT_DIR / pid
    np.savez_compressed(stem.with_suffix(".npz"), **bands)
    meta = {
        "property_id": pid, "property_name": prop["name"], **grid.sidecar(), "buffer_m": BUFFER_M,
        "bands": [{"name": n, "dtype": d, "units": u, "description": desc}
                  for n, (d, u, desc) in BAND_INFO.items()],
        "files": {"npz": f"{pid}.npz"},
        "landcover_classes": {str(k): v for k, v in habitat_rules.LANDCOVER_NAMES.items()},
        "lidar": {"source": lidar_ept.EPT_URL, "acquired": [d.isoformat() for d in acquired],
                  "leaf_off": True},
        "sources": {**LAYERS, "osm": "OpenStreetMap via Overpass (ODbL)", "trails": "trails.geojson"},
        "parameters": {"tree_height_m": TREE_HEIGHT_M, "cover_radius_m": COVER_RADIUS_M,
                       "forest_min_cover": FOREST_MIN_COVER, "forest_min_gap_m2": FOREST_MIN_GAP_M2,
                       "forest_min_patch_m2": FOREST_MIN_PATCH_M2,
                       "max_distance_m": MAX_DISTANCE_M, "edge_scale_m": habitat_rules.EDGE_SCALE_M},
        "generated_at": now_iso(),
    }
    write_json(meta, stem.with_suffix(".json"), indent=1)
    return {"grid": grid, "bands": bands, "meta": meta}


def build(refresh: bool = False, property_ids=DEMO_PROPERTY_IDS):
    props = load_properties()
    trails = gpd.read_file(OUT / "trails.geojson").to_crs(CRS_WORK)
    results = {}
    for pid in property_ids:
        prop = props.loc[props["id"] == pid].iloc[0]
        result = build_property(prop, trails, refresh)
        g, b = result["grid"], result["bands"]
        inside = b["in_property"] == 1
        means = ", ".join(f"{s}={b[f'suitability_{s}'][inside].mean():.2f}" for s in habitat_rules.SPECIES)
        print(f"habitat {pid}: {g.width}x{g.height} cells @ {g.cell} m; canopy>=5m "
              f"{(b['canopy_height_m'][inside] >= TREE_HEIGHT_M).mean():.0%} of property; "
              f"mean suitability in property: {means}")
        results[pid] = result
    return results


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="refetch sources instead of using the cache")
    ap.add_argument("--only", nargs="*", default=list(DEMO_PROPERTY_IDS), help="property ids")
    args = ap.parse_args()
    build(args.refresh, args.only)
