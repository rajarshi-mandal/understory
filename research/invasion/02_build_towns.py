import json
import pathlib
import re

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import shapely

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXTERNAL = ROOT / "data/external/regional"
OUT = ROOT / "data/processed/regional"
SOURCES = OUT / "sources"
CRS_COMPUTE = 26986

SNAP_M = 250
FERRY_LINKS = [("TISBURY", "FALMOUTH"), ("OAK BLUFFS", "FALMOUTH"),
               ("NANTUCKET", "BARNSTABLE"), ("GOSNOLD", "NEW BEDFORD")]
MA05_DISTRICT = 5
MA05_MIN_SHARE = 0.01


def display_name(key):
    return key.title().replace("-By-The-", "-by-the-")


def load_towns():
    towns = gpd.read_file(EXTERNAL / "ma_towns_generalized.geojson").to_crs(CRS_COMPUTE)
    towns["geometry"] = shapely.make_valid(towns.geometry.values)
    towns = towns.rename(columns={"TOWN": "key"}).sort_values("key").reset_index(drop=True)
    towns["idx"] = np.arange(1, len(towns) + 1)
    census = pd.DataFrame(json.loads((SOURCES / "census2020_towns.json").read_text()))
    census = census.rename(columns={"TOWN20": "key", "POP2020": "pop2020"})
    towns = towns.merge(census[["key", "pop2020", "ALAND20"]], on="key", how="left", validate="1:1")
    assert towns.pop2020.notna().all(), "every MassGIS town must have a Census 2020 record"
    towns["land_km2"] = towns.ALAND20 / 1e6
    centroids = towns.geometry.centroid
    towns["x_m"], towns["y_m"] = centroids.x.round(1), centroids.y.round(1)
    towns["town"] = towns.key.map(display_name)
    towns["county"] = towns.COUNTY.str.title()
    return towns


def mdar_listings():
    mdar = gpd.read_file(EXTERNAL / "mdar_slf_towns_2026-10-12.geojson")
    status = {"infested": "infested", "Individual find of spotted lanternfly detected": "individual_find"}
    assert set(mdar.SLF_Status) <= set(status), f"unexpected status: {set(mdar.SLF_Status)}"
    return pd.DataFrame({
        "key": mdar.TOWN,
        "slf_year_listed": [min(int(y) for y in re.findall(r"\d{4}", s)) for s in mdar.SLF_DateFound],
        "slf_status": mdar.SLF_Status.map(status),
    })


def adjacency(towns):
    geoms = towns.geometry.values
    left, right = towns.sindex.query(towns.geometry.buffer(SNAP_M), predicate="intersects")
    edges = [(i, j, geoms[i].distance(geoms[j])) for i, j in zip(left, right) if i < j]
    edges = pd.DataFrame(edges, columns=["i", "j", "gap_m"]).query("gap_m <= @SNAP_M")
    edges["kind"] = "land"
    idx = dict(zip(towns.key, towns.index))
    ferries = pd.DataFrame([(min(idx[a], idx[b]), max(idx[a], idx[b])) for a, b in FERRY_LINKS],
                           columns=["i", "j"]).assign(gap_m=np.nan, kind="ferry")
    edges = pd.concat([edges, ferries], ignore_index=True)
    graph = nx.Graph(list(zip(edges.i, edges.j)))
    graph.add_nodes_from(towns.index)
    assert nx.is_connected(graph), "adjacency graph must be connected for the ICAR prior"
    edges[["i", "j"]] = edges[["i", "j"]] + 1
    return edges.round({"gap_m": 1})


def ma05_share(towns):
    districts = gpd.read_file(SOURCES / "congress118.geojson").to_crs(CRS_COMPUTE)
    district = shapely.make_valid(districts.loc[districts.DIST_NUM == MA05_DISTRICT].union_all())
    return towns.geometry.intersection(district).area / towns.geometry.area


def main():
    towns = load_towns()
    towns = towns.merge(mdar_listings(), on="key", how="left", validate="1:1")
    towns["slf_year_listed"] = towns.slf_year_listed.astype("Int64")
    towns["ma05_share"] = ma05_share(towns).round(3)
    towns["ma05"] = towns.ma05_share >= MA05_MIN_SHARE
    edges = adjacency(towns)

    cols = ["idx", "key", "town", "county", "pop2020", "land_km2", "x_m", "y_m",
            "ma05", "ma05_share", "slf_year_listed", "slf_status"]
    towns[cols].round({"land_km2": 3}).to_csv(OUT / "towns.csv", index=False)
    edges.to_csv(OUT / "town_edges.csv", index=False)

    degree = np.bincount(np.r_[edges.i, edges.j], minlength=len(towns) + 1)[1:]
    print(f"{len(towns)} towns, population {towns.pop2020.sum():,}")
    print(f"{(edges.kind == 'land').sum()} land edges (snap {SNAP_M} m), {(edges.kind == 'ferry').sum()} ferry links; "
          f"degree min/median/max {degree.min()}/{np.median(degree):.0f}/{degree.max()}")
    listed = towns.dropna(subset=["slf_status"])
    print("MDAR listings by year and status:")
    print(listed.pivot_table(index="slf_year_listed", columns="slf_status", values="key",
                             aggfunc="count", fill_value=0).to_string())
    ma05 = towns[towns.ma05]
    split = towns[(towns.ma05_share > 0.02) & (towns.ma05_share < 0.98)]
    print(f"MA-05 towns (>= {MA05_MIN_SHARE:.0%} of land in district): {len(ma05)}; "
          f"listed: {ma05.slf_status.notna().sum()}; infested: {(ma05.slf_status == 'infested').sum()}")
    print("  not listed:", ", ".join(ma05.loc[ma05.slf_status.isna(), "town"]) or "none")
    print("  split towns:", ", ".join(f"{t} ({s:.0%})" for t, s in zip(split.town, split.ma05_share)))


if __name__ == "__main__":
    main()
