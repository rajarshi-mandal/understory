from __future__ import annotations

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from shapely.ops import nearest_points

import osm_layers
import trail_topology as topo
from fetch import arcgis_layer
from geo_common import CRS_WORK, OUT, load_properties, now_iso, write_geojson

TOWN_TRAILS = ("https://services.arcgis.com/bP0owepHkr9WxF4V/arcgis/rest/services/"
               "Trails_LIVE/FeatureServer/1")
OFFICIAL_TYPES = {"conservation", "noncon", "easement", "driveway"}
UNOFFICIAL_STATUS = {"To be retired", "Retired", "Abandoned", "Archive"}

EXTENT_BUFFER_M = 150.0
OSM_DUPLICATE_M = 12.0
OSM_MIN_PIECE_M = 30.0
OSM_CONNECT_M = 15.0
ENDPOINT_SNAP_M = 3.0
BRIDGE_M = 10.0
ROAD_ENTRANCE_M = 20.0
BOUNDARY_TOL_M = 1.0

OSM_TRAIL_HIGHWAYS = {"path", "footway", "track", "bridleway", "steps"}
OSM_SKIP_FOOTWAY = {"sidewalk", "crossing", "access_aisle", "traffic_island"}
PUBLIC_ROADS = {"primary", "secondary", "tertiary", "unclassified", "residential",
                "living_street", "road"}


def clip_lines(gdf: gpd.GeoDataFrame, area) -> gpd.GeoDataFrame:
    gdf = gdf.copy()
    gdf["geometry"] = gdf.geometry.intersection(area)
    gdf = gdf.explode(index_parts=False)
    gdf = gdf[gdf.geometry.geom_type == "LineString"]
    return gdf[gdf.geometry.length >= 1.0].reset_index(drop=True)


def town_trails(extent, refresh: bool) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    lr = arcgis_layer("lexington_trails_local_routes", TOWN_TRAILS, refresh=refresh)
    lr = lr.explode(index_parts=False)
    official = lr[(lr["Status"] == "Existing") & lr["TrailType"].isin(OFFICIAL_TYPES)]
    unofficial = lr[(lr["TrailType"] == "rogue") | lr["Status"].isin(UNOFFICIAL_STATUS)]
    official = clip_lines(official, extent)
    names = official["Name"].fillna("").str.strip()
    official = gpd.GeoDataFrame({
        "source": "town",
        "source_id": official["GlobalID"].str.strip("{}").str.lower(),
        "name": names.where(names != "", None),
        "area_name": official["Area_Name"],
        "trail_type": official["TrailType"],
        "surface": official["SurfaceTyp"],
        "status": official["Status"],
    }, geometry=official.geometry.values, crs=CRS_WORK)
    return official, unofficial


def osm_gap_fill(extent, town: gpd.GeoDataFrame, unofficial: gpd.GeoDataFrame,
                 refresh: bool) -> gpd.GeoDataFrame:
    osm = osm_layers.paths(refresh)
    tags = osm["tags"]
    keep = (osm["highway"].isin(OSM_TRAIL_HIGHWAYS)
            & ~tags.map(lambda t: t.get("footway") in OSM_SKIP_FOOTWAY)
            & ~tags.map(lambda t: t.get("access") in ("private", "no") or t.get("foot") in ("private", "no"))
            & ~tags.map(lambda t: t.get("informal") == "yes"))
    osm = clip_lines(osm[keep], extent)
    covered = shapely.union_all([*town.geometry, *unofficial.geometry]).buffer(OSM_DUPLICATE_M)
    osm["geometry"] = osm.geometry.difference(covered)
    osm = osm.explode(index_parts=False)
    osm = osm[(osm.geometry.geom_type == "LineString") & (osm.geometry.length >= OSM_MIN_PIECE_M)]
    osm = osm.reset_index(drop=True)
    piece_no = osm.groupby("osm_id").cumcount()
    return gpd.GeoDataFrame({
        "source": "osm",
        "source_id": [f"way/{i}" if n == 0 else f"way/{i}#{n}" for i, n in zip(osm["osm_id"], piece_no)],
        "name": [t.get("name") for t in osm["tags"]],
        "area_name": None,
        "trail_type": osm["highway"],
        "surface": [t.get("surface") or ("boardwalk" if t.get("bridge") == "boardwalk" else None)
                    for t in osm["tags"]],
        "status": None,
    }, geometry=osm.geometry.values, crs=CRS_WORK)


def connectors(osm: gpd.GeoDataFrame, network: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    net = shapely.union_all(list(network.geometry))
    rows = []
    for geom in osm.geometry:
        for end in (Point(geom.coords[0]), Point(geom.coords[-1])):
            d = end.distance(net)
            if 0.5 < d <= OSM_CONNECT_M:
                target = nearest_points(end, net)[1]
                rows.append(LineString([end, target]))
    return _connector_frame(rows)


def bridge_components(G, extent) -> gpd.GeoDataFrame:
    component = {n: c for c, comp in enumerate(nx.connected_components(G)) for n in comp}
    edges = [(d["geometry"], component[u]) for u, _, d in G.edges(data=True)]
    tree = shapely.STRtree([g for g, _ in edges])
    rows = []
    for n, d in G.nodes(data=True):
        p = Point(d["x"], d["y"])
        if G.degree(n) != 1 or p.distance(extent.boundary) < 0.5:
            continue
        near = [(edges[j][0].distance(p), j) for j in tree.query(p, predicate="dwithin", distance=BRIDGE_M)
                if edges[j][1] != component[n]]
        if near:
            rows.append(LineString([p, nearest_points(p, edges[min(near)[1]][0])[1]]))
    return _connector_frame(rows)


def _connector_frame(lines: list[LineString]) -> gpd.GeoDataFrame:
    links = gpd.GeoDataFrame({"geometry": lines}, geometry="geometry", crs=CRS_WORK)
    return links.assign(source="connector", source_id=None, name=None, area_name=None,
                        trail_type="connector", surface=None, status=None)


def _with_ids(parts: list[gpd.GeoDataFrame], props: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    trails = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), geometry="geometry", crs=CRS_WORK)
    trails["id"] = [f"{s}-{i:05d}" for i, s in enumerate(trails["source"])]
    trails["length_m"] = trails.geometry.length.round(1)
    trails["property_ids"] = [props.loc[props.geometry.intersection(g).length > BOUNDARY_TOL_M, "id"].tolist()
                              for g in trails.geometry]
    return trails


def build(refresh: bool = False):
    props = load_properties()
    extent = props.union_all().buffer(EXTENT_BUFFER_M)
    town, unofficial = town_trails(extent, refresh)
    osm = osm_gap_fill(extent, town, unofficial, refresh)
    parts = [town, osm, connectors(osm, town)]

    roads = osm_layers.roads(refresh)
    roads = roads[roads.intersects(extent.buffer(ROAD_ENTRANCE_M))
                  & ~roads["tags"].map(lambda t: t.get("bridge") == "yes" or t.get("tunnel") == "yes")]
    public = roads[roads["highway"].isin(PUBLIC_ROADS)]
    not_driveway = roads["tags"].map(lambda t: t.get("service")) != "driveway"
    trailhead = roads[roads["highway"].isin(PUBLIC_ROADS) | ((roads["highway"] == "service") & not_driveway)]
    trails = _with_ids(parts, props)
    G, flags = build_graph(trails, props, public, trailhead, extent)
    bridges = bridge_components(G, extent)
    if len(bridges):
        trails = _with_ids([*parts, bridges], props)

    trails_out = trails[["id", "source", "source_id", "name", "area_name", "trail_type", "surface",
                         "status", "length_m", "property_ids", "geometry"]]
    write_geojson(trails_out, OUT / "trails.geojson", metadata={
        "description": "Walking trails within 150 m of Lexington conservation land",
        "sources": {"town": TOWN_TRAILS, "osm": "OpenStreetMap via Overpass (ODbL)"},
        "generated_at": now_iso()})
    print(f"trails: {len(trails)} segments ({(trails.source == 'town').sum()} town, "
          f"{(trails.source == 'osm').sum()} osm, {(trails.source == 'connector').sum()} connectors), "
          f"{trails.length_m.sum() / 1000:.1f} km")
    return trails


def build_graph(trails: gpd.GeoDataFrame, props: gpd.GeoDataFrame, public_roads: gpd.GeoDataFrame,
                trailhead_roads: gpd.GeoDataFrame, extent):
    lines = list(trails.geometry)
    attrs = [{k: None if pd.isna(v) else v for k, v in r.items()}
             for r in trails[["id", "source", "name", "surface"]].to_dict("records")]
    order = sorted(range(len(lines)), key=lambda i: trails.at[i, "source"] != "town")
    lines, attrs = [lines[i] for i in order], [attrs[i] for i in order]

    lines = topo.snap_endpoints(lines, ENDPOINT_SNAP_M)
    lines, splits = topo.snap_dangles_to_lines(lines, ENDPOINT_SNAP_M)
    boundaries = {f"boundary:{pid}": list(shapely.get_parts(shapely.boundary(geom)))
                  for pid, geom in zip(props["id"], props.geometry)}
    pieces, crossings = topo.split_lines(lines, splits, {"road": list(public_roads.geometry), **boundaries})
    G = topo.build_graph(pieces, attrs)

    xy = {n: (d["x"], d["y"]) for n, d in G.nodes(data=True)}
    nodes = list(xy)
    tree = cKDTree(np.array([xy[n] for n in nodes]))
    flags = {n: {"entrance_types": set(), "entrance_property_ids": set(), "road_name": None,
                 "road_distance_m": None} for n in nodes}

    def nodes_near(points, tol=0.1):
        if not points:
            return []
        hits = tree.query_ball_point(np.array([(p.x, p.y) for p in points]), tol)
        return sorted({nodes[i] for h in hits for i in h})

    road_lines = list(trailhead_roads.geometry)
    road_names = list(trailhead_roads["name"])
    road_tree = shapely.STRtree(road_lines) if road_lines else None

    def nearest_road(p: Point):
        j = road_tree.nearest(p)
        return road_lines[j].distance(p), road_names[j]

    for n in nodes_near(crossings["road"]):
        flags[n]["entrance_types"].add("road")
        flags[n]["road_distance_m"], flags[n]["road_name"] = 0.0, nearest_road(Point(xy[n]))[1]
    for label, pts in crossings.items():
        if label.startswith("boundary:"):
            for n in nodes_near(pts):
                flags[n]["entrance_types"].add("boundary")
                flags[n]["entrance_property_ids"].add(label.split(":", 1)[1])

    extent_edge = extent.boundary
    for n in nodes:
        if G.degree(n) != 1:
            continue
        p = Point(xy[n])
        flags[n]["extent_cut"] = p.distance(extent_edge) < 0.5
        if road_tree is not None:
            d, name = nearest_road(p)
            if d <= ROAD_ENTRANCE_M and not flags[n]["extent_cut"]:
                flags[n]["entrance_types"].add("road")
                flags[n]["road_distance_m"], flags[n]["road_name"] = round(d, 1), name
        for pid, geom in zip(props["id"], props.geometry):
            if geom.boundary.distance(p) <= BOUNDARY_TOL_M:
                flags[n]["entrance_types"].add("boundary")
                flags[n]["entrance_property_ids"].add(pid)

    keep = {n for n in nodes if flags[n]["entrance_types"] or flags[n].get("extent_cut")}
    topo.contract_degree2(G, keep)
    return G, flags


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="refetch sources instead of using the cache")
    build(ap.parse_args().refresh)
