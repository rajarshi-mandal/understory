from __future__ import annotations

import json
import time

import geopandas as gpd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from geo_common import CRS_WORK, SOURCES, USER_AGENT, now_iso

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)


def session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=6, backoff_factor=2.0, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET", "POST"), respect_retry_after_header=True)
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=32))
    return s


SESSION = session()


def record_source(name: str, entry: dict) -> None:
    manifest_path = SOURCES / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    manifest[name] = entry
    SOURCES.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def arcgis_layer(name: str, layer_url: str, where: str = "1=1",
                 envelope: tuple[float, float, float, float] | None = None,
                 refresh: bool = False) -> gpd.GeoDataFrame:
    cache = SOURCES / "arcgis" / f"{name}.gpkg"
    if cache.exists() and not refresh:
        return gpd.read_file(cache)

    query = {"where": where, "f": "json"}
    if envelope:
        query.update(geometry=",".join(f"{v:.3f}" for v in envelope),
                     geometryType="esriGeometryEnvelope", inSR="26986",
                     spatialRel="esriSpatialRelIntersects")
    ids = _post(f"{layer_url}/query", {**query, "returnIdsOnly": "true"}).get("objectIds") or []
    meta = _get(layer_url, {"f": "json"})
    chunk = min(int(meta.get("maxRecordCount") or 1000), 500)

    features = []
    for i in range(0, len(ids), chunk):
        page = _post(f"{layer_url}/query", {
            "objectIds": ",".join(map(str, ids[i:i + chunk])), "outFields": "*",
            "returnGeometry": "true", "outSR": "26986", "f": "geojson"})
        features += page.get("features", [])
    if len(features) != len(ids):
        raise RuntimeError(f"{name}: expected {len(ids)} features, got {len(features)}")

    gdf = gpd.GeoDataFrame.from_features(features, crs=CRS_WORK) if features else \
        gpd.GeoDataFrame(geometry=[], crs=CRS_WORK)
    cache.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(cache, driver="GPKG")
    record_source(f"arcgis/{name}", {"url": layer_url, "where": where, "envelope_26986": envelope,
                                     "layer_name": meta.get("name"),
                                     "copyright": meta.get("copyrightText"),
                                     "data_last_edit": (meta.get("editingInfo") or {}).get("dataLastEditDate"),
                                     "count": len(gdf), "fetched_at": now_iso()})
    return gdf


def overpass(name: str, query: str, refresh: bool = False) -> dict:
    cache = SOURCES / "osm" / f"{name}.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text())
    errors = []
    for endpoint in OVERPASS_ENDPOINTS:
        for attempt in range(2):
            try:
                r = SESSION.post(endpoint, data={"data": query}, timeout=300)
                if r.ok and r.headers.get("content-type", "").startswith("application/json"):
                    data = r.json()
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(json.dumps(data))
                    record_source(f"osm/{name}", {
                        "url": endpoint, "query": query, "count": len(data.get("elements", [])),
                        "osm_base": data.get("osm3s", {}).get("timestamp_osm_base"),
                        "license": "ODbL 1.0 (c) OpenStreetMap contributors", "fetched_at": now_iso()})
                    return data
                errors.append(f"{endpoint}: HTTP {r.status_code} {r.text[:120]!r}")
            except requests.RequestException as e:
                errors.append(f"{endpoint}: {e!r}")
            time.sleep(10 * (attempt + 1))
    raise RuntimeError("all Overpass endpoints failed:\n" + "\n".join(errors))


def osm_lines(data: dict) -> gpd.GeoDataFrame:
    from shapely.geometry import LineString
    rows = [{"osm_id": e["id"], "tags": e.get("tags", {}),
             "geometry": LineString([(p["lon"], p["lat"]) for p in e["geometry"]])}
            for e in data.get("elements", []) if e["type"] == "way" and len(e.get("geometry", [])) >= 2]
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326").to_crs(CRS_WORK)


def bbox_query(bounds_4326: tuple[float, float, float, float]) -> str:
    w, s, e, n = bounds_4326
    return f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"


def _get(url: str, params: dict) -> dict:
    r = SESSION.get(url, params=params, timeout=120)
    r.raise_for_status()
    return _checked(r.json(), url)


def _post(url: str, data: dict) -> dict:
    r = SESSION.post(url, data=data, timeout=180)
    r.raise_for_status()
    return _checked(r.json(), url)


def _checked(payload: dict, url: str) -> dict:
    if "error" in payload:
        raise RuntimeError(f"ArcGIS error from {url}: {payload['error']}")
    return payload
