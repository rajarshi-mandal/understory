from __future__ import annotations

import json

import geopandas as gpd
import shapely

from fetch import arcgis_layer
from geo_common import CONFIG_DIR, CRS_WORK, OUT, TOWN_ID, TOWN_NAME, now_iso, write_geojson
from names import clean_site_name, match_score, slugify

MASSGIS_OPENSPACE = ("https://gis.eea.mass.gov/server/rest/services/"
                     "Protected_and_Recreational_OpenSpace_Polygons/FeatureServer/0")
TOWN_CONSERVATION = ("https://services.arcgis.com/bP0owepHkr9WxF4V/arcgis/rest/services/"
                     "TownOwnedParcels/FeatureServer/723")

CONCOM = "Town of Lexington Conservation Commission"
FULL_MATCH = 1.0
TOWN_PARCEL_MIN_UNCOVERED = 0.5
TOWN_PARCEL_MAX_GAP_M = 100.0
SLIVER_M = 2.0
MIN_PIECE_M2 = 200.0
GAP_CLOSE_M = 0.5
MIN_HOLE_M2 = 100.0


def load_massgis(refresh: bool) -> gpd.GeoDataFrame:
    os_ = arcgis_layer("massgis_openspace_lexington", MASSGIS_OPENSPACE,
                       where=f"TOWN_ID={TOWN_ID}", refresh=refresh)
    town_owned = os_["FEE_OWNER"] == "Town of Lexington"
    concom = os_["MANAGER"] == CONCOM
    named = os_["SITE_NAME"].fillna("").str.contains("Conservation Area", case=False)
    not_recreation = os_["PRIM_PURP"] != "R"
    sel = os_[town_owned & (concom | named) & not_recreation].copy()
    return sel.explode(index_parts=False).reset_index(drop=True)


def load_town_parcels(refresh: bool) -> gpd.GeoDataFrame:
    tc = arcgis_layer("lexington_conservation_parcels", TOWN_CONSERVATION, refresh=refresh)
    manager = tc["MANAGER"].fillna("").str.lower()
    tc = tc[(manager == "") | manager.str.contains("conserv")].copy()
    tc["SITE_NAME"] = tc["SITE_NAME"].fillna("").str.strip()
    return tc[tc["SITE_NAME"] != ""].reset_index(drop=True)


def name_unnamed(os_: gpd.GeoDataFrame, town: gpd.GeoDataFrame) -> None:
    for i in os_.index[os_["SITE_NAME"].isna()]:
        geom = os_.at[i, "geometry"]
        overlap = town.geometry.intersection(geom).area
        os_.at[i, "SITE_NAME"] = (town.at[overlap.idxmax(), "SITE_NAME"] if overlap.max() > 0
                                  else f"Conservation parcel {os_.at[i, 'OS_ID']}")


def assign_massgis(os_: gpd.GeoDataFrame, canon: list[dict]) -> list[dict]:
    os_["group"] = None
    groups = []
    for entry in canon:
        queries = entry.get("components", [entry["name"]]) + entry.get("aliases", [])
        g = {"name": entry["name"], "demo": entry.get("demo", False), "queries": queries}
        for q in queries:
            for site in sorted(os_.loc[os_["group"].isna(), "SITE_NAME"].unique()):
                score = match_score(q, site)
                if score >= FULL_MATCH:
                    os_.loc[(os_["SITE_NAME"] == site) & os_["group"].isna(), "group"] = g["name"]
        groups.append(g)

    rest = os_[os_["group"].isna()]
    by_name: dict[str, list[str]] = {}
    for site in sorted(rest["SITE_NAME"].unique()):
        display = clean_site_name(site)
        key = next((k for k in by_name if match_score(k, display) >= FULL_MATCH
                    and match_score(display, k) >= FULL_MATCH), display)
        by_name.setdefault(key, []).append(site)
    for display, sites in by_name.items():
        os_.loc[os_["SITE_NAME"].isin(sites), "group"] = display
        groups.append({"name": display, "demo": False, "queries": [display]})
    return groups


def assign_town_parcels(town: gpd.GeoDataFrame, os_: gpd.GeoDataFrame, groups: list[dict]) -> gpd.GeoDataFrame:
    massgis_union = os_.union_all()
    town = town.copy()
    town["uncovered"] = town.geometry.difference(massgis_union)
    town["uncovered_share"] = town["uncovered"].area / town.geometry.area
    town["group"] = None
    for g in groups:
        g_land = os_.loc[os_["group"] == g["name"]].union_all() if (os_["group"] == g["name"]).any() else None
        for q in g["queries"]:
            for i in town.index[town["group"].isna()]:
                if match_score(q, town.at[i, "SITE_NAME"]) < FULL_MATCH:
                    continue
                if g_land is not None and town.at[i, "geometry"].distance(g_land) > TOWN_PARCEL_MAX_GAP_M:
                    continue
                town.at[i, "group"] = g["name"]
    added = town[town["group"].notna() & (town["uncovered_share"] > TOWN_PARCEL_MIN_UNCOVERED)].copy()
    added["geometry"] = [_drop_slivers(g) for g in added["uncovered"]]
    added = added[~added.geometry.is_empty]
    return added


def _drop_slivers(geom):
    opened = geom.buffer(-SLIVER_M).buffer(SLIVER_M)
    parts = [p for p in getattr(opened, "geoms", [opened]) if p.area >= MIN_PIECE_M2]
    return shapely.MultiPolygon(parts) if parts else shapely.Polygon()


def dissolve(parts: list) -> shapely.MultiPolygon:
    geom = shapely.make_valid(shapely.union_all(parts))
    geom = geom.buffer(GAP_CLOSE_M, join_style="mitre").buffer(-GAP_CLOSE_M, join_style="mitre")
    polys = []
    for p in getattr(geom, "geoms", [geom]):
        if p.geom_type != "Polygon" or p.area < MIN_PIECE_M2:
            continue
        holes = [h for h in p.interiors if shapely.Polygon(h).area >= MIN_HOLE_M2]
        polys.append(shapely.Polygon(p.exterior, holes))
    return shapely.MultiPolygon(polys)


def build(refresh: bool = False) -> gpd.GeoDataFrame:
    canon = json.loads((CONFIG_DIR / "properties.json").read_text())["properties"]
    os_ = load_massgis(refresh)
    town = load_town_parcels(refresh)
    name_unnamed(os_, town)
    groups = assign_massgis(os_, canon)
    added = assign_town_parcels(town, os_, groups)

    records = []
    for g in groups:
        massgis_parts = os_.loc[os_["group"] == g["name"]]
        town_parts = added.loc[added["group"] == g["name"]]
        parts = list(massgis_parts.geometry) + list(town_parts.geometry)
        if not parts:
            continue
        geom = dissolve(parts)
        pid = slugify(g["name"])
        records.append({
            "id": pid, "name": g["name"], "town": TOWN_NAME, "area_m2": round(geom.area, 1),
            "area_acres": round(geom.area / 4046.8564224, 2), "demo": g["demo"],
            "sources": sorted({"massgis_openspace"} if len(massgis_parts) else set())
                       + (["lexington_conservation_parcels"] if len(town_parts) else []),
            "massgis_os_ids": sorted(massgis_parts["OS_ID"].dropna().unique().tolist()),
            "town_parcels_added": sorted(town_parts["Map_Lot_ID"].dropna().unique().tolist()),
            "geometry": geom})

    props = gpd.GeoDataFrame(records, crs=CRS_WORK)
    props = props.sort_values(["demo", "area_m2"], ascending=[False, False]).reset_index(drop=True)
    assert props["id"].is_unique, props["id"][props["id"].duplicated()].tolist()

    write_geojson(props, OUT / "properties.geojson", metadata={
        "description": "Town of Lexington conservation areas (Property contract)",
        "sources": {"massgis_openspace": MASSGIS_OPENSPACE,
                    "lexington_conservation_parcels": TOWN_CONSERVATION},
        "crs": "EPSG:4326", "area_crs": CRS_WORK, "generated_at": now_iso()})
    print(f"properties: {len(props)}; total {props.area_m2.sum() / 4046.86:.0f} acres; "
          f"{len(added)} town parcels added")
    return props


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="refetch sources instead of using the cache")
    build(ap.parse_args().refresh)
