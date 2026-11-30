from __future__ import annotations


import geopandas as gpd
import numpy as np
from rasterio.features import rasterize
from scipy import ndimage, signal

import sdm_common as C
import sdm_lidar
import sdm_sources
import sdm_terrain

import build_habitat as BH
import osm_layers

FOOTWAY_EXCLUDE = {"sidewalk", "crossing", "traffic_island", "access_aisle"}
PATH_HIGHWAYS = {"path", "track", "steps", "bridleway", "cycleway", "footway"}
EDGE_CLIP_M = 300.0
IMPERVIOUS_RADIUS_M = 250.0

BANDS = {
    "canopy_cover": ("float32", "fraction", "Share of cells within 10 m with canopy >= 5 m"),
    "building": ("uint8", "0/1", "Building (>= 2 lidar class-6 returns per cell)"),
    "dist_water_m": ("float32", "m", "Distance to open water or a stream channel"),
    "dist_road_m": ("float32", "m", "Distance to an OSM road (driveways and parking aisles excluded)"),
    "dist_building_m": ("float32", "m", "Distance to an OSM building footprint"),
    "landcover": ("uint8", "code", "MassGIS Land Cover/Land Use 2016 COVERCODE (C-CAP)"),
    "canopy_height_10m": ("float32", "m", "Mean canopy height within 10 m"),
    "edge_signed_m": ("float32", "m", f"Distance to forest edge, + inside / - outside forest, clipped to +-{EDGE_CLIP_M:.0f} m"),
    "dist_path_m": ("float32", "m", "Distance to any footpath (trails.geojson + OSM paths, no sidewalks)"),
    "impervious_250m": ("float32", "fraction", f"Share of impervious land cover within {IMPERVIOUS_RADIUS_M:.0f} m"),
    "wetland": ("uint8", "0/1", "MassDEP vegetated wetland"),
    "open_water": ("uint8", "0/1", "Open-water polygon (MassGIS lakes and ponds, MassDEP open water); streams excluded"),
    "slope_deg": ("float32", "degrees", "Slope of the 10 m lidar DTM"),
    "twi": ("float32", "ln(m)", "Topographic wetness index ln(a / tan b), 10 m DTM, MFD routing"),
    "zone": ("uint8", "0/1", "Inside Lexington + 1 km (study extent)"),
}


def save(name: str, arr: np.ndarray) -> None:
    C.STACK_DIR.mkdir(parents=True, exist_ok=True)
    np.save(C.STACK_DIR / f"{name}.npy", arr.astype(BANDS[name][0]))


def lidar_bands() -> None:
    wg = sdm_lidar.work_grid()
    region = rasterize([(sdm_lidar.region(), 1)], out_shape=wg.shape, transform=wg.transform,
                       fill=0, dtype="uint8").astype(bool)
    with C.Timer("lidar aggregates"):
        agg = sdm_lidar.aggregate()
    with C.Timer("terrain + canopy"):
        surf = sdm_lidar.terrain_and_canopy(agg, wg, region)
    del agg
    chm = surf["canopy_height_m"]
    tree = chm >= BH.TREE_HEIGHT_M
    kernel = BH.disk(int(BH.COVER_RADIUS_M / C.CELL_M))
    kernel = kernel / kernel.sum()
    with C.Timer("canopy cover + forest + edges"):
        cover = ndimage.convolve(tree.astype(np.float32), kernel.astype(np.float32), mode="nearest")
        chm10 = ndimage.convolve(chm, kernel.astype(np.float32), mode="nearest")
        forest = cover >= BH.FOREST_MIN_COVER
        forest = ~BH.drop_small(~forest, int(BH.FOREST_MIN_GAP_M2 / C.CELL_M ** 2))
        forest = BH.drop_small(forest, int(BH.FOREST_MIN_PATCH_M2 / C.CELL_M ** 2))
        outside = ~region
        d_in = ndimage.distance_transform_edt(forest | outside, sampling=C.CELL_M)
        d_out = ndimage.distance_transform_edt(~forest | outside, sampling=C.CELL_M)
        edge = np.where(forest, d_in, d_out)
    tg = C.town_grid()
    crop = lambda a: wg.crop(a, tg)
    save("canopy_cover", crop(np.clip(cover, 0, 1)))
    save("edge_signed_m", crop(np.clip(np.where(forest, edge, -edge), -EDGE_CLIP_M, EDGE_CLIP_M)))
    save("canopy_height_10m", crop(chm10))
    save("building", crop(surf["building"]))
    with C.Timer("slope + TWI (10 m)"):
        slope, twi = sdm_terrain.slope_twi(surf["dtm_m"], region & np.isfinite(surf["dtm_m"]), C.CELL_M)
    save("slope_deg", crop(slope))
    save("twi", crop(twi))


def path_lines(trails: gpd.GeoDataFrame) -> gpd.GeoSeries:
    p = osm_layers.paths()
    tags = p["tags"]
    keep = p["highway"].isin(PATH_HIGHWAYS)
    keep &= ~tags.map(lambda t: t.get("footway") in FOOTWAY_EXCLUDE)
    keep &= ~tags.map(lambda t: t.get("informal") == "yes")
    return gpd.GeoSeries(list(trails.geometry) + list(p.geometry[keep]), crs=C.CRS_WORK)


def vector_bands() -> None:
    tg = C.town_grid()
    vg = tg.padded(int(C.VECTOR_PAD_M / C.CELL_M))
    layers = sdm_sources.vector_layers()
    wet, lakes, streams, lclu = layers["wetlands"], layers["lakes"], layers["streams"], layers["landcover"]
    with C.Timer("water + wetland"):
        is_water = wet["IT_VALC"].isin(BH.OPEN_WATER_CODES).to_numpy()
        water = (BH.burn(wet.geometry[is_water], vg) | BH.burn(lakes.geometry, vg)
                 | BH.burn(streams.geometry, vg, all_touched=True)).astype(bool)
        wetland = BH.burn(wet.geometry[~is_water], vg).astype(bool)
        water_wetland = np.where(water, 2, np.where(wetland, 1, 0)).astype(np.uint8)
        save("wetland", vg.crop(water_wetland == 1, tg))
        ponds = (BH.burn(wet.geometry[is_water], vg) | BH.burn(lakes.geometry, vg)).astype(bool)
        save("open_water", vg.crop(ponds, tg))
        save("dist_water_m", vg.crop(BH.distance_m(water, C.CELL_M), tg))
    trails = gpd.read_file(C.OUT / "trails.geojson").to_crs(C.CRS_WORK)
    roads = osm_layers.roads()
    service = roads["tags"].map(lambda t: t.get("service"))
    roads = roads[~service.isin(BH.NON_ROAD_SERVICE)]
    buildings = BH.osm_buildings(False)
    with C.Timer("distance bands"):
        for name, geoms in (("dist_path_m", path_lines(trails)),
                            ("dist_road_m", roads.geometry), ("dist_building_m", buildings.geometry)):
            present = BH.burn(geoms, vg, all_touched=True).astype(bool)
            save(name, vg.crop(BH.distance_m(present, C.CELL_M), tg))
    with C.Timer("land cover"):
        lc = BH._burn_values(lclu.geometry, lclu["COVERCODE"], tg)
        save("landcover", lc)
        r = int(IMPERVIOUS_RADIUS_M / C.CELL_M)
        k = BH.disk(r).astype(np.float32)
        imp = signal.fftconvolve((lc == 2).astype(np.float32), k, mode="same")
        n = signal.fftconvolve(np.ones(lc.shape, np.float32), k, mode="same")
        save("impervious_250m", np.clip(imp / n, 0, 1))
    save("zone", C.zone_mask(tg))


def build() -> None:
    with C.Timer("vector bands"):
        vector_bands()
    with C.Timer("lidar bands"):
        lidar_bands()
    tg = C.town_grid()
    print(f"covariates: {len(BANDS)} bands on {tg.width}x{tg.height} @ {tg.cell} m -> {C.STACK_DIR}")


if __name__ == "__main__":
    build()
