from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor

import geopandas as gpd
import pandas as pd

import sdm_common as C
from fetch import SESSION, _get, _post

MASSGIS = "https://arcgisserver.digital.mass.gov/arcgisserver/rest/services/AGOL"
LAYERS = {
    "wetlands": f"{MASSGIS}/DEP_Wetlands_FieldMaps/FeatureServer/1",
    "lakes": f"{MASSGIS}/Massachusetts_Water_Features_NoLabels/FeatureServer/6",
    "streams": f"{MASSGIS}/Massachusetts_Water_Features_NoLabels/FeatureServer/5",
    "landcover": f"{MASSGIS}/LandCoverLandUse2016/FeatureServer/0",
}
ARCGIS_PAGE = 1000
ARCGIS_THREADS = 3

INAT_V2 = "https://api.inaturalist.org/v2/observations"
INAT_FIELDS = ("id,location,positional_accuracy,obscured,geoprivacy,taxon_geoprivacy,quality_grade,"
               "observed_on,captive,user.id,taxon.id,taxon.name,taxon.rank,taxon.ancestor_ids")
PER_PAGE = 200
REQUEST_INTERVAL_S = 1.1
MAX_ACCURACY_M = 30.0


def arcgis_layer(name: str, envelope, out_fields: str = "*", refresh: bool = False) -> gpd.GeoDataFrame:
    cache = C.SDM_SOURCES / "arcgis" / f"{name}.gpkg"
    if cache.exists() and not refresh:
        return gpd.read_file(cache)
    url = LAYERS[name]
    query = {"where": "1=1", "f": "json", "geometry": ",".join(f"{v:.3f}" for v in envelope),
             "geometryType": "esriGeometryEnvelope", "inSR": "26986", "spatialRel": "esriSpatialRelIntersects"}
    ids = sorted(_post(f"{url}/query", {**query, "returnIdsOnly": "true"}).get("objectIds") or [])
    meta = _get(url, {"f": "json"})
    chunks = [ids[i:i + ARCGIS_PAGE] for i in range(0, len(ids), ARCGIS_PAGE)]

    def page(chunk):
        return _post(f"{url}/query", {"objectIds": ",".join(map(str, chunk)), "outFields": out_fields,
                                      "returnGeometry": "true", "outSR": "26986", "f": "geojson"})["features"]

    t0 = time.time()
    with ThreadPoolExecutor(ARCGIS_THREADS) as pool:
        features = [f for fs in pool.map(page, chunks) for f in fs]
    if len(features) != len(ids):
        raise RuntimeError(f"{name}: expected {len(ids)} features, got {len(features)}")
    gdf = gpd.GeoDataFrame.from_features(features, crs=C.CRS_WORK) if features else \
        gpd.GeoDataFrame(geometry=[], crs=C.CRS_WORK)
    cache.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(cache, driver="GPKG")
    C.record_source(f"arcgis/{name}", {"url": url, "envelope_26986": list(envelope), "out_fields": out_fields,
                                       "layer_name": meta.get("name"), "copyright": meta.get("copyrightText"),
                                       "count": len(gdf), "fetched_at": C.now_iso(),
                                       "seconds": round(time.time() - t0, 1)})
    print(f"  {name}: {len(gdf)} features ({time.time() - t0:.0f} s)", flush=True)
    return gdf


def vector_layers(refresh: bool = False) -> dict[str, gpd.GeoDataFrame]:
    g = C.town_grid()
    pad = g.padded(int(C.VECTOR_PAD_M / C.CELL_M)).bounds
    return {"wetlands": arcgis_layer("wetlands", pad, refresh=refresh),
            "lakes": arcgis_layer("lakes", pad, refresh=refresh),
            "streams": arcgis_layer("streams", pad, refresh=refresh),
            "landcover": arcgis_layer("landcover", g.bounds, out_fields="COVERCODE", refresh=refresh)}


def inat_bbox() -> tuple[float, float, float, float]:
    return tuple(gpd.GeoSeries([C.zone()], crs=C.CRS_WORK).to_crs("EPSG:4326").total_bounds)


def fetch_tracheophyta(refresh: bool = False) -> list[dict]:
    cache = C.SDM_SOURCES / "inat" / "tracheophyta.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text())
    minlon, minlat, maxlon, maxlat = inat_bbox()
    params = {"taxon_id": C.TRACHEOPHYTA, "quality_grade": "research,needs_id",
              "swlat": f"{minlat:.5f}", "swlng": f"{minlon:.5f}", "nelat": f"{maxlat:.5f}",
              "nelng": f"{maxlon:.5f}", "per_page": PER_PAGE, "order": "asc", "order_by": "id",
              "fields": INAT_FIELDS}
    results, last_id, total, t0 = [], 0, None, time.time()
    while True:
        tick = time.time()
        r = SESSION.get(INAT_V2, params={**params, "id_above": last_id}, timeout=90)
        r.raise_for_status()
        page = r.json()
        total = page["total_results"] if total is None else total
        results += page["results"]
        if len(results) % 5000 < PER_PAGE:
            print(f"  inat: {len(results)}/{total} ({(time.time() - t0) / 60:.1f} min)", flush=True)
        if len(page["results"]) < PER_PAGE:
            break
        last_id = page["results"][-1]["id"]
        time.sleep(max(0.0, REQUEST_INTERVAL_S - (time.time() - tick)))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(results, separators=(",", ":")))
    C.record_source("inat/tracheophyta", {"url": INAT_V2, "params": params, "count": len(results),
                                          "total_results_at_start": total, "fetched_at": C.now_iso(),
                                          "request_interval_s": REQUEST_INTERVAL_S,
                                          "license": "per-observation; coordinates used, no media"})
    return results


def records(refresh: bool = False) -> tuple[gpd.GeoDataFrame, dict]:
    raw = fetch_tracheophyta(refresh)
    rows, rejected = [], {"accuracy missing or > 30 m": 0, "obscured / private": 0, "captive": 0,
                          "no location": 0}
    for o in raw:
        acc = o.get("positional_accuracy")
        if acc is None or acc > MAX_ACCURACY_M:
            rejected["accuracy missing or > 30 m"] += 1
            continue
        if o.get("obscured") or o.get("geoprivacy") in ("obscured", "private") \
                or o.get("taxon_geoprivacy") in ("obscured", "private"):
            rejected["obscured / private"] += 1
            continue
        if o.get("captive"):
            rejected["captive"] += 1
            continue
        if not o.get("location"):
            rejected["no location"] += 1
            continue
        lat, lon = map(float, o["location"].split(","))
        taxon = o.get("taxon") or {}
        lineage = set(taxon.get("ancestor_ids") or []) | {taxon.get("id")}
        rows.append({"obs_id": o["id"], "user_id": (o.get("user") or {}).get("id"),
                     "taxon_id": taxon.get("id"), "taxon_name": taxon.get("name"), "rank": taxon.get("rank"),
                     "quality_grade": o["quality_grade"], "observed_on": o.get("observed_on"),
                     "accuracy_m": float(acc), "lon": lon, "lat": lat,
                     **{s: tid in lineage for s, tid in C.SPECIES.items()}})
    df = pd.DataFrame(rows)
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326").to_crs(C.CRS_WORK)
    inside = gdf.within(C.zone()).to_numpy()
    rejected["outside Lexington + 1 km"] = int((~inside).sum())
    gdf = gdf[inside].sort_values("obs_id").reset_index(drop=True)
    summary = {"downloaded": len(raw), "kept": len(gdf), "rejected": rejected,
               "presences_raw": {s: int(gdf[s].sum()) for s in C.SPECIES}}
    return gdf, summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--only", choices=["vector", "inat"], default=None)
    a = ap.parse_args()
    if a.only in (None, "inat"):
        g, s = records(a.refresh)
        print(json.dumps(s, indent=1))
    if a.only in (None, "vector"):
        vector_layers(a.refresh)
