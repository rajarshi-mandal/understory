import pathlib

import geopandas as gpd
import numpy as np
import pandas as pd
import scipy.sparse as sp
import shapely
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXTERNAL = ROOT / "data/external/regional"
OUT = ROOT / "data/processed/regional"
SOURCES = OUT / "sources"
CRS_COMPUTE = 26986
NODE_SPACING_M = 200
SNAP_M = 50


def load_networks():
    rail = gpd.read_file(f"zip://{SOURCES / 'trains.zip'}", layer="TRAINS_ARC")
    assert rail.crs.to_epsg() == CRS_COMPUTE
    highway = gpd.read_file(SOURCES / "major_highways.geojson").to_crs(CRS_COMPUTE)
    assert set(highway.ADMIN_TYPE) == {1, 2}, "expected interstates (1) and US routes (2) only"
    return {"rail": rail.loc[rail.TYPE.isin([1, 2]), "geometry"], "highway": highway.geometry}


def build_graph(lines):
    parts = shapely.segmentize(shapely.get_parts(shapely.union_all(shapely.get_parts(lines.values))),
                               NODE_SPACING_M)
    xy, part = shapely.get_coordinates(parts, return_index=True)
    nodes, node_of = np.unique(np.round(xy, 2), axis=0, return_inverse=True)
    consecutive = part[1:] == part[:-1]
    a, b = node_of[:-1][consecutive], node_of[1:][consecutive]
    length = np.hypot(*(xy[1:][consecutive] - xy[:-1][consecutive]).T)

    n = len(nodes)
    _, component = connected_components(sp.coo_matrix((length, (a, b)), shape=(n, n)), directed=False)
    dangling = np.flatnonzero(np.bincount(np.r_[a, b], minlength=n) == 1)
    links = [(end, j) for end, near in zip(dangling, cKDTree(nodes).query_ball_point(nodes[dangling], SNAP_M))
             for j in near if component[j] != component[end]]
    la, lb = np.array(links, dtype=int).reshape(-1, 2).T
    a, b = np.r_[a, la], np.r_[b, lb]
    length = np.r_[length, np.hypot(*(nodes[la] - nodes[lb]).T)]
    graph = sp.coo_matrix((length, (a, b)), shape=(n, n)).tocsr()
    graph = graph.maximum(graph.T)

    _, component = connected_components(graph, directed=False)
    giant = component == np.bincount(component).argmax()
    print(f"    {n} nodes, {len(links)} gap links, giant component {giant.mean():.1%} of nodes")
    return graph, nodes, giant


def town_distances(towns, polygons, graph, nodes, giant):
    points = gpd.GeoDataFrame(geometry=gpd.points_from_xy(*nodes[giant].T), crs=CRS_COMPUTE)
    points["node"] = np.flatnonzero(giant)
    inside = gpd.sjoin(points, polygons[["idx", "geometry"]], predicate="within")
    centroid = towns.set_index("idx")[["x_m", "y_m"]]
    inside["d_centroid"] = np.hypot(inside.geometry.x - centroid.loc[inside.idx, "x_m"].values,
                                    inside.geometry.y - centroid.loc[inside.idx, "y_m"].values)
    rep = inside.sort_values("d_centroid").drop_duplicates("idx").set_index("idx")["node"].sort_index()
    km = dijkstra(graph, directed=False, indices=rep.values)[:, rep.values] / 1000
    i, j = np.triu_indices(len(rep), k=1)
    pairs = pd.DataFrame({"i": rep.index[i], "j": rep.index[j], "km": km[i, j].round(2)})
    return pairs[np.isfinite(pairs.km)], rep


def main():
    towns = pd.read_csv(OUT / "towns.csv")
    polygons = gpd.read_file(EXTERNAL / "ma_towns_generalized.geojson").to_crs(CRS_COMPUTE)
    polygons["geometry"] = shapely.make_valid(polygons.geometry.values)
    polygons = polygons.merge(towns[["idx", "key"]], left_on="TOWN", right_on="key", validate="1:1")

    for mode, lines in load_networks().items():
        print(f"{mode}: {lines.length.sum() / 1000:,.0f} km of line")
        graph, nodes, giant = build_graph(lines)
        pairs, rep = town_distances(towns, polygons, graph, nodes, giant)
        pairs.to_csv(OUT / f"network_km_{mode}.csv", index=False)
        print(f"    {len(rep)} towns on the network, {len(pairs)} connected pairs, "
              f"median pair distance {pairs.km.median():.0f} km")


if __name__ == "__main__":
    main()
