from __future__ import annotations

from fetch import arcgis_layer
from geo_common import TOWN_ID

TOWNS = ("https://arcgisserver.digital.mass.gov/arcgisserver/rest/services/AGOL/"
         "Census2020_Towns/FeatureServer/2")


def build(refresh: bool = False):
    town = arcgis_layer("massgis_town_lexington", TOWNS, where=f"TOWN_ID={TOWN_ID}", refresh=refresh)
    return town


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="refetch sources instead of using the cache")
    build(ap.parse_args().refresh)
