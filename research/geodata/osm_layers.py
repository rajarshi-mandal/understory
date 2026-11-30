from __future__ import annotations

import geopandas as gpd

from fetch import bbox_query, osm_lines, overpass

OSM_BBOX = (-71.31, 42.395, -71.16, 42.515)

ROAD_HIGHWAYS = ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
                 "residential", "living_street", "service", "road", "motorway_link",
                 "trunk_link", "primary_link", "secondary_link", "tertiary_link")
PATH_HIGHWAYS = ("path", "footway", "track", "bridleway", "steps", "cycleway")


def _ways(name: str, highways: tuple[str, ...], refresh: bool) -> gpd.GeoDataFrame:
    pattern = "|".join(highways)
    query = (f'[out:json][timeout:240];way["highway"~"^({pattern})$"]({bbox_query(OSM_BBOX)});'
             "out geom tags;")
    gdf = osm_lines(overpass(name, query, refresh=refresh))
    gdf["highway"] = [t.get("highway") for t in gdf["tags"]]
    gdf["name"] = [t.get("name") for t in gdf["tags"]]
    return gdf


def roads(refresh: bool = False) -> gpd.GeoDataFrame:
    return _ways("roads", ROAD_HIGHWAYS, refresh)


def paths(refresh: bool = False) -> gpd.GeoDataFrame:
    return _ways("paths", PATH_HIGHWAYS, refresh)
