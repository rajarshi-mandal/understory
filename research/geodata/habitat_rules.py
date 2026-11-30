from __future__ import annotations

import numpy as np

IMPERVIOUS, DEVELOPED_OPEN, CULTIVATED, PASTURE_HAY, GRASSLAND = 2, 5, 6, 7, 8
DECIDUOUS, EVERGREEN, SCRUB_SHRUB = 9, 10, 12
FORESTED_WETLAND, SHRUB_WETLAND, EMERGENT_WETLAND = 13, 14, 15
BARE, WATER, AQUATIC_BED = 20, 21, 22
LANDCOVER_NAMES = {
    0: "No data", 2: "Impervious", 5: "Developed Open Space", 6: "Cultivated", 7: "Pasture/Hay",
    8: "Grassland", 9: "Deciduous Forest", 10: "Evergreen Forest", 12: "Scrub/Shrub",
    13: "Palustrine Forested Wetland", 14: "Palustrine Scrub/Shrub Wetland",
    15: "Palustrine Emergent Wetland", 20: "Bare Land", 21: "Water", 22: "Palustrine Aquatic Bed",
}
UNKNOWN_BASE = 0.5

EDGE_SCALE_M = 30.0

LANDCOVER_BASE = {
    "oriental_bittersweet": {
        DEVELOPED_OPEN: 0.6, CULTIVATED: 0.3, PASTURE_HAY: 0.5, GRASSLAND: 0.6, DECIDUOUS: 0.8,
        EVERGREEN: 0.6, SCRUB_SHRUB: 1.0, FORESTED_WETLAND: 0.6, SHRUB_WETLAND: 0.5,
        EMERGENT_WETLAND: 0.2, BARE: 0.4},
    "burning_bush": {
        DEVELOPED_OPEN: 0.5, CULTIVATED: 0.2, PASTURE_HAY: 0.3, GRASSLAND: 0.3, DECIDUOUS: 1.0,
        EVERGREEN: 0.8, SCRUB_SHRUB: 0.8, FORESTED_WETLAND: 0.4, SHRUB_WETLAND: 0.3,
        EMERGENT_WETLAND: 0.1, BARE: 0.2},
    "knotweed": {
        DEVELOPED_OPEN: 0.9, CULTIVATED: 0.4, PASTURE_HAY: 0.6, GRASSLAND: 0.7, DECIDUOUS: 0.5,
        EVERGREEN: 0.3, SCRUB_SHRUB: 0.7, FORESTED_WETLAND: 0.5, SHRUB_WETLAND: 0.6,
        EMERGENT_WETLAND: 0.5, BARE: 1.0},
    "tree_of_heaven": {
        DEVELOPED_OPEN: 1.0, CULTIVATED: 0.4, PASTURE_HAY: 0.6, GRASSLAND: 0.6, DECIDUOUS: 0.4,
        EVERGREEN: 0.3, SCRUB_SHRUB: 0.6, FORESTED_WETLAND: 0.1, SHRUB_WETLAND: 0.1,
        EMERGENT_WETLAND: 0.05, BARE: 1.0},
}
SPECIES = tuple(LANDCOVER_BASE)


def decay(distance_m: np.ndarray, scale_m: float) -> np.ndarray:
    return np.exp(-np.asarray(distance_m, dtype=np.float32) / scale_m)


def landcover_base(species: str, landcover: np.ndarray) -> np.ndarray:
    lut = np.full(256, UNKNOWN_BASE, dtype=np.float32)
    lut[[IMPERVIOUS, WATER, AQUATIC_BED]] = 0.0
    for code, value in LANDCOVER_BASE[species].items():
        lut[code] = value
    return lut[landcover]


def oriental_bittersweet(b: dict) -> np.ndarray:
    light = 1.0 - b["canopy_cover"]
    edge = decay(b["dist_forest_edge_m"], EDGE_SCALE_M)
    light_factor = 0.4 + 0.6 * np.maximum(light, edge)
    corridor = np.maximum(decay(b["dist_trail_m"], 50.0), decay(b["dist_road_m"], 50.0))
    return landcover_base("oriental_bittersweet", b["landcover"]) * light_factor * (0.75 + 0.25 * corridor)


def burning_bush(b: dict) -> np.ndarray:
    shade_factor = 0.7 + 0.3 * b["canopy_cover"]
    source = np.maximum(decay(b["dist_building_m"], 100.0), decay(b["dist_road_m"], 100.0))
    return landcover_base("burning_bush", b["landcover"]) * shade_factor * (0.5 + 0.5 * source)


def knotweed(b: dict) -> np.ndarray:
    light_factor = 0.35 + 0.65 * (1.0 - b["canopy_cover"])
    corridor = np.maximum(decay(b["dist_water_m"], 40.0), decay(b["dist_road_m"], 25.0))
    return landcover_base("knotweed", b["landcover"]) * light_factor * (0.3 + 0.7 * corridor)


def tree_of_heaven(b: dict) -> np.ndarray:
    light_factor = 0.1 + 0.9 * (1.0 - b["canopy_cover"])
    corridor = decay(b["dist_road_m"], 50.0)
    return landcover_base("tree_of_heaven", b["landcover"]) * light_factor * (0.3 + 0.7 * corridor)


RULES = {"oriental_bittersweet": oriental_bittersweet, "burning_bush": burning_bush,
         "knotweed": knotweed, "tree_of_heaven": tree_of_heaven}


def suitability(bands: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    blocked = (bands["water_wetland"] == 2) | (bands["building"] == 1)
    out = {}
    for species, rule in RULES.items():
        s = np.clip(rule(bands), 0.0, 1.0).astype(np.float32)
        s[blocked] = 0.0
        out[species] = s
    return out
