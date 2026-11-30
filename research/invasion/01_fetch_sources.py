import argparse
import json
import math
import pathlib
import re
import time

import requests
import shapely
import shapely.geometry

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXTERNAL = ROOT / "data/external/regional"
SOURCES = ROOT / "data/processed/regional/sources"

MASSGIS = "https://arcgisserver.digital.mass.gov/arcgisserver/rest/services/AGOL"
TRAINS_ZIP = "https://s3.us-east-1.amazonaws.com/download.massgis.digital.mass.gov/shapefiles/state/trains.zip"
INAT_V1 = "https://api.inaturalist.org/v1"
INAT_V2 = "https://api.inaturalist.org/v2"
USER_AGENT = "understory-research"
INAT_DELAY_S = 2.0
MA_PLACE_ID = 2
TREE_OF_HEAVEN = 57278
PLANTAE = 47126
GRID_ZOOM = 10

GRID_QUERIES = {
    "all_rg_2025": {"quality_grade": "research", "d2": "2025-12-31", "created_d2": "2025-12-31"},
    "plantae_rg_2020": {"taxon_id": PLANTAE, "quality_grade": "research",
                        "d2": "2020-12-31", "created_d2": "2025-12-31"},
}
FONTS_CSS = ("https://fonts.googleapis.com/css2?family=Fraunces:wght@400;600"
             "&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500")

session = requests.Session()
session.headers["User-Agent"] = USER_AGENT
_last_inat_call = 0.0


def get(url, params=None, inat=False, tries=6):
    global _last_inat_call
    for attempt in range(tries):
        if inat:
            time.sleep(max(0.0, _last_inat_call + INAT_DELAY_S - time.monotonic()))
            _last_inat_call = time.monotonic()
        try:
            r = session.get(url, params=params, timeout=120)
            if r.status_code == 200:
                return r
            print(f"  ! HTTP {r.status_code} for {r.url}")
        except requests.RequestException as e:
            print(f"  ! {e!r}")
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"giving up on {url} {params}")


def cached(path, refresh):
    if path.exists() and not refresh:
        print(f"  cached  {path.relative_to(ROOT)}")
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    return False


def write_json(path, obj):
    path.write_text(json.dumps(obj))
    print(f"  wrote   {path.relative_to(ROOT)}")


def fetch_census_towns(refresh):
    path = SOURCES / "census2020_towns.json"
    if cached(path, refresh):
        return
    params = {"where": "1=1", "outFields": "TOWN20,TOWN_ID,COUNTY20,POP2020,ALAND20,AWATER20",
              "returnGeometry": "false", "f": "json"}
    rows = get(f"{MASSGIS}/Census2020_Towns/MapServer/2/query", params).json()["features"]
    write_json(path, [f["attributes"] for f in rows])


def fetch_trains(refresh):
    path = SOURCES / "trains.zip"
    if cached(path, refresh):
        return
    path.write_bytes(get(TRAINS_ZIP).content)
    print(f"  wrote   {path.relative_to(ROOT)}")


def fetch_geojson_layer(path, url, where, out_fields, refresh):
    if cached(path, refresh):
        return
    params = {"where": where, "outFields": out_fields, "outSR": 4326, "f": "geojson"}
    write_json(path, get(url, params).json())


def fetch_inat_tree_of_heaven(refresh):
    path = SOURCES / "inat_tree_of_heaven.json"
    if cached(path, refresh):
        return
    fields = ("id,observed_on,created_at,quality_grade,location,positional_accuracy,"
              "obscured,geoprivacy,taxon_geoprivacy")
    records, id_above = [], 0
    while True:
        params = {"taxon_id": TREE_OF_HEAVEN, "place_id": MA_PLACE_ID, "order_by": "id",
                  "order": "asc", "id_above": id_above, "per_page": 200, "fields": fields}
        page = get(f"{INAT_V2}/observations", params, inat=True).json()["results"]
        if not page:
            break
        records += page
        id_above = page[-1]["id"]
        print(f"    tree of heaven: {len(records)}")
    write_json(path, records)


def fetch_inat_slf_created_at(refresh):
    path = SOURCES / "inat_slf_created_at.json"
    if cached(path, refresh):
        return
    ids = [o["id"] for o in json.loads((EXTERNAL / "inat_slf_ma_2026-10-12.json").read_text())]
    created = {}
    for i in range(0, len(ids), 200):
        params = {"id": ",".join(map(str, ids[i:i + 200])), "per_page": 200,
                  "fields": "id,created_at"}
        for o in get(f"{INAT_V2}/observations", params, inat=True).json()["results"]:
            created[str(o["id"])] = o["created_at"]
        print(f"    SLF created_at: {len(created)}/{len(ids)}")
    write_json(path, created)


def ma_tiles(zoom):
    towns = [shapely.make_valid(shapely.geometry.shape(f["geometry"])) for f in json.loads(
        (EXTERNAL / "ma_towns_generalized.geojson").read_text())["features"]]
    index = shapely.STRtree(towns)
    n = 2 ** zoom

    def tile_x(lon):
        return int((lon + 180) / 360 * n)

    def tile_y(lat):
        return int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)

    def tile_box(x, y):
        lon = [x / n * 360 - 180, (x + 1) / n * 360 - 180]
        lat = [math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * v / n)))) for v in (y + 1, y)]
        return shapely.geometry.box(lon[0], lat[0], lon[1], lat[1])

    min_lon, min_lat, max_lon, max_lat = shapely.total_bounds(towns)
    return [(x, y) for x in range(tile_x(min_lon), tile_x(max_lon) + 1)
            for y in range(tile_y(max_lat), tile_y(min_lat) + 1)
            if len(index.query(tile_box(x, y), predicate="intersects"))]


def fetch_inat_grid(name, query, refresh):
    path = SOURCES / f"inat_grid_{name}.json"
    if cached(path, refresh):
        return
    params = {"place_id": MA_PLACE_ID, **query}
    expected = get(f"{INAT_V1}/observations", {**params, "per_page": 0}, inat=True).json()["total_results"]
    cells = {}
    for x, y in ma_tiles(GRID_ZOOM):
        tile = get(f"{INAT_V1}/grid/{GRID_ZOOM}/{x}/{y}.grid.json", params, inat=True).json()
        for cell in tile["data"].values():
            cells[(cell["latitude"], cell["longitude"])] = cell["cellCount"]
    total = sum(cells.values())
    print(f"    grid {name}: {len(cells)} cells, {total} observations (API total {expected})")
    write_json(path, {"query": params, "zoom": GRID_ZOOM, "api_total": expected,
                      "cells": [{"lat": a, "lon": b, "n": n} for (a, b), n in cells.items()]})


def fetch_fonts(refresh):
    font_dir = SOURCES / "fonts"
    if cached(font_dir / "fonts.css", refresh):
        return
    css = get(FONTS_CSS).text
    for block in css.split("@font-face")[1:]:
        family = re.search(r"font-family: '([^']+)'", block).group(1)
        weight = re.search(r"font-weight: (\d+)", block).group(1)
        url = re.search(r"url\((\S+?\.ttf)\)", block).group(1)
        (font_dir / f"{family.replace(' ', '')}-{weight}.ttf").write_bytes(get(url).content)
    (font_dir / "fonts.css").write_text(css)
    print(f"  wrote   {font_dir.relative_to(ROOT)}/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="re-download cached sources")
    refresh = ap.parse_args().refresh
    print("MassGIS / MassDOT layers")
    fetch_census_towns(refresh)
    fetch_trains(refresh)
    fetch_geojson_layer(SOURCES / "major_highways.geojson", f"{MASSGIS}/MajorHighways/FeatureServer/0/query",
                        "ADMIN_TYPE IN (1, 2)", "ADMIN_TYPE,RT_NUMBER", refresh)
    fetch_geojson_layer(SOURCES / "congress118.geojson", f"{MASSGIS}/Congress118/FeatureServer/1/query",
                        "1=1", "DIST_NUM,REP", refresh)
    print("iNaturalist")
    fetch_inat_slf_created_at(refresh)
    fetch_inat_tree_of_heaven(refresh)
    for name, query in GRID_QUERIES.items():
        fetch_inat_grid(name, query, refresh)
    print("Fonts")
    fetch_fonts(refresh)


if __name__ == "__main__":
    main()
