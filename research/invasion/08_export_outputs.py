import json
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXTERNAL = ROOT / "data/external/regional"
OUT = ROOT / "data/processed/regional"
RESULTS = ROOT / "research/invasion/results"
FORECAST_YEAR = 2027
YEARS = range(2020, FORECAST_YEAR)
GENERATED = "2026-10-12"


def nullable_int(value):
    return None if pd.isna(value) else int(value)


def main():
    towns = pd.read_csv(OUT / "towns.csv")
    covariates = pd.read_csv(OUT / "town_covariates.csv")
    forecast = pd.read_csv(RESULTS / "forecast_table.csv")
    summary = json.loads((RESULTS / "summary.json").read_text())["forecast_2027"]
    slf = pd.read_csv(OUT / "inat_slf_obs.csv", parse_dates=["observed_on"])

    table = (towns.merge(covariates[["idx", "inat_total", "inat_first_year"]], on="idx")
             .merge(forecast[["idx", "p_mean", "p_lo90", "p_hi90"]], on="idx", how="left"))
    infested = table.slf_status.eq("infested")
    assert table.loc[~infested, "p_mean"].notna().all(), "every town not yet infested needs a forecast"

    properties = {}
    for row in table.itertuples():
        p, ci = (1.0, [1.0, 1.0]) if row.slf_status == "infested" else (row.p_mean, [row.p_lo90, row.p_hi90])
        properties[row.key] = {
            "town": row.town, "county": row.county,
            "slf_year_listed": nullable_int(row.slf_year_listed),
            "status": None if pd.isna(row.slf_status) else row.slf_status,
            "p_next_year": round(float(p), 4), "ci90": [round(float(v), 4) for v in ci],
            "inat_signal": int(row.inat_total),
            "ma05": bool(row.ma05), "inat_first_year": nullable_int(row.inat_first_year),
        }
    shapes = json.loads((EXTERNAL / "ma_towns_generalized.geojson").read_text())
    features = [{"type": "Feature", "properties": properties[f["properties"]["TOWN"]], "geometry": f["geometry"]}
                for f in shapes["features"]]
    collection = {
        "type": "FeatureCollection",
        "metadata": {
            "generated": GENERATED, "forecast_year": FORECAST_YEAR,
            "p_next_year": f"P(town on the MDAR infested list by the end of {FORECAST_YEAR}); 1 for towns already infested",
            "ci90": "90% posterior credible interval of p_next_year",
            "inat_signal": "research-grade, unobscured iNaturalist SLF records (accuracy <= 1 km) in the town, to 2026-10-12",
            "model": "research/invasion (Bayesian discrete-time hazard, Stan), fit to MDAR listings 2021-2026",
        },
        "features": features,
    }
    (OUT / "towns_forecast.geojson").write_text(json.dumps(collection, separators=(",", ":")))

    by_year = []
    observed_year = slf.observed_on.dt.year
    names = towns.set_index("idx").town
    for year in YEARS:
        listed = towns[towns.slf_year_listed <= year]
        sightings = slf[observed_year == year].groupby("idx").size()
        by_year.append({
            "year": year,
            "infested": sorted(listed.loc[listed.slf_status == "infested", "town"]),
            "new_infested": sorted(towns.loc[(towns.slf_year_listed == year) & (towns.slf_status == "infested"), "town"]),
            "individual_find": sorted(listed.loc[listed.slf_status == "individual_find", "town"]),
            "inat_sightings": {names[i]: int(n) for i, n in sightings.items()},
        })
    at_risk = forecast.sort_values("p_mean", ascending=False)
    timeline = {
        "generated": GENERATED,
        "definitions": {
            "infested": "towns on the MDAR infested list by the end of the year (cumulative)",
            "new_infested": "towns first listed as infested in that year (MDAR SLF_DateFound, year only)",
            "individual_find": "towns whose only MDAR record is an individual find (cumulative)",
            "inat_sightings": "qualifying iNaturalist SLF records observed in that year, by town",
            "forecast": "posterior mean and 90% interval of P(first infested listing in the forecast year)",
        },
        "years": by_year,
        "forecast": {
            "year": FORECAST_YEAR,
            "expected_new_towns": round(summary["expected_new"], 1),
            "new_towns_ci90": summary["new_ci90"],
            "towns": [{"town": r.town, "p": round(r.p_mean, 4), "ci90": [round(r.p_lo90, 4), round(r.p_hi90, 4)]}
                      for r in at_risk.itertuples()],
        },
    }
    (OUT / "towns_by_year.json").write_text(json.dumps(timeline, indent=1))

    print(f"towns_forecast.geojson: {len(features)} towns ({infested.sum()} infested, {(~infested).sum()} forecast)")
    print(f"towns_by_year.json: {len(by_year)} years, infested by 2026: {len(by_year[-1]['infested'])}, "
          f"forecast towns: {len(timeline['forecast']['towns'])}")


if __name__ == "__main__":
    main()
