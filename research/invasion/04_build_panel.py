import json
import pathlib

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.optimize import minimize
from scipy.special import betaln, gammaln

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXTERNAL = ROOT / "data/external/regional"
OUT = ROOT / "data/processed/regional"
SOURCES = OUT / "sources"
CRS_COMPUTE = 26986

FIRST_YEAR, LAST_YEAR = 2021, 2027
SNAPSHOT = pd.Timestamp("2026-10-12")
MAX_ACCURACY_M = 1000
NEAREST_TOWN_M = 1000
HOST_WINDOW_END = 2020
POP_REF, D_REF_KM, D_MIN_KM, DECAY = 10_000, 10.0, 5.0, 2.0


def town_assigner():
    polygons = gpd.read_file(EXTERNAL / "ma_towns_generalized.geojson").to_crs(CRS_COMPUTE)
    polygons["geometry"] = shapely.make_valid(polygons.geometry.values)
    idx = pd.read_csv(OUT / "towns.csv").set_index("key").idx
    polygons["idx"] = polygons.TOWN.map(idx)

    def assign(lon, lat):
        points = gpd.GeoDataFrame(geometry=gpd.points_from_xy(lon, lat), crs=4326).to_crs(CRS_COMPUTE)
        hit = gpd.sjoin_nearest(points, polygons[["idx", "geometry"]], max_distance=NEAREST_TOWN_M)
        return hit[~hit.index.duplicated()].idx.reindex(points.index)

    return assign


def usable(records):
    obscured = records.obscured.astype(bool) | records.geoprivacy.isin(["obscured", "private"])
    accurate = ~(records.positional_accuracy > MAX_ACCURACY_M)
    return records[(records.quality_grade == "research") & ~obscured & accurate & records.observed_on.notna()]


def split_location(records):
    lat, lon = zip(*(map(float, s.split(",")) for s in records.location))
    return np.array(lon), np.array(lat)


def slf_records(assign):
    raw = pd.DataFrame(json.loads((EXTERNAL / "inat_slf_ma_2026-10-12.json").read_text()))
    created = json.loads((SOURCES / "inat_slf_created_at.json").read_text())
    obs = usable(raw).copy()
    obs["created_at"] = obs.id.astype(str).map(created)
    obs["idx"] = assign(*split_location(obs)).values
    obs = obs.dropna(subset=["idx", "created_at"]).astype({"idx": int})
    obs["observed_on"] = pd.to_datetime(obs.observed_on)
    obs["created_year"] = pd.to_datetime(obs.created_at, utc=True).dt.tz_convert("America/New_York").dt.year
    counts = {"snapshot": len(raw), "after_filters": len(usable(raw)), "in_ma_towns": len(obs)}
    return obs[["id", "idx", "observed_on", "created_at", "created_year"]], counts


def tree_of_heaven_counts(assign, n_towns):
    raw = pd.DataFrame(json.loads((SOURCES / "inat_tree_of_heaven.json").read_text()))
    obs = usable(raw)
    obs = obs[pd.to_datetime(obs.created_at, utc=True) < pd.Timestamp("2026-01-01", tz="UTC")]
    idx = assign(*split_location(obs)).values
    year = pd.to_datetime(obs.observed_on).dt.year.values

    def count(mask):
        return np.bincount(idx[mask & ~np.isnan(idx)].astype(int), minlength=n_towns + 1)[1:]

    return {"toh_rg_2020": count(year <= HOST_WINDOW_END)}


def grid_counts(assign, name, n_towns):
    cells = pd.DataFrame(json.loads((SOURCES / f"inat_grid_{name}.json").read_text())["cells"])
    idx = assign(cells.lon.values, cells.lat.values)
    return np.bincount(idx.dropna().astype(int), weights=cells.n[idx.notna()], minlength=n_towns + 1)[1:]


def beta_binomial_logit(successes, trials):
    k, n = successes.astype(float), np.maximum(trials, successes).astype(float)

    def neg_loglik(log_ab):
        a, b = np.exp(log_ab)
        log_choose = gammaln(n + 1) - gammaln(k + 1) - gammaln(n - k + 1)
        return -np.sum(log_choose + betaln(k + a, n - k + b) - betaln(a, b))

    a, b = np.exp(minimize(neg_loglik, x0=np.log([1.0, 300.0]), method="Nelder-Mead").x)
    q = (k + a) / (n + a + b)
    return np.log(q / (1 - q)), (a, b)


def static_covariates(towns, assign):
    n = len(towns)
    cov = pd.DataFrame({"idx": towns.idx})
    cov["effort_rg_2025"] = grid_counts(assign, "all_rg_2025", n)
    cov["plantae_rg_2020"] = grid_counts(assign, "plantae_rg_2020", n)
    for name, counts in tree_of_heaven_counts(assign, n).items():
        cov[name] = counts
    cov["host_logit"], ab = beta_binomial_logit(cov.toh_rg_2020.values, cov.plantae_rg_2020.values)
    cov["log_effort"] = np.log1p(cov.effort_rg_2025)
    cov["log_popdens"] = np.log(towns.pop2020 / towns.land_km2)
    return cov.round(4), ab


def gravity_kernel(towns, edges, mode):
    n = len(towns)
    km = np.full((n, n), np.nan)
    pairs = pd.read_csv(OUT / f"network_km_{mode}.csv")
    km[pairs.i - 1, pairs.j - 1] = km[pairs.j - 1, pairs.i - 1] = pairs.km
    kernel = (towns.pop2020.values[None, :] / POP_REF) * (np.maximum(km, D_MIN_KM) / D_REF_KM) ** -DECAY
    land = edges[edges.kind == "land"]
    kernel[land.i - 1, land.j - 1] = kernel[land.j - 1, land.i - 1] = 0
    return np.nan_to_num(kernel, nan=0.0)


def build_panel(towns, edges, slf):
    n = len(towns)
    infested_year = np.where(towns.slf_status.eq("infested"), towns.slf_year_listed, np.inf)
    land = edges[edges.kind == "land"]
    neighbours = np.zeros((n, n))
    neighbours[land.i - 1, land.j - 1] = neighbours[land.j - 1, land.i - 1] = 1
    xy = towns[["x_m", "y_m"]].values
    centroid_km = np.hypot(*(xy[:, None, :] - xy[None, :, :]).transpose(2, 0, 1)) / 1000
    kernels = {mode: gravity_kernel(towns, edges, mode) for mode in ("rail", "highway")}

    rows = []
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        source = infested_year <= year - 1
        known_slf = slf[slf.created_year <= year - 1]
        nearest = np.where(source.any(), centroid_km[:, source].min(axis=1, initial=np.inf), np.nan)
        rows.append(pd.DataFrame({
            "idx": towns.idx, "year": year,
            "at_risk": ~source,
            "y": np.where(year <= SNAPSHOT.year, (infested_year == year).astype(float), np.nan),
            "nbr_infested": neighbours[:, source].sum(axis=1).astype(int),
            "dist_nearest_km": np.round(nearest, 2),
            "rail_pressure": kernels["rail"][:, source].sum(axis=1).round(4),
            "highway_pressure": kernels["highway"][:, source].sum(axis=1).round(4),
            "inat_prior": np.bincount(known_slf.idx, minlength=n + 1)[1:],
        }))
    panel = pd.concat(rows, ignore_index=True)
    panel["y"] = panel.y.astype("Int64")
    return panel


def main():
    towns = pd.read_csv(OUT / "towns.csv")
    edges = pd.read_csv(OUT / "town_edges.csv")
    assign = town_assigner()

    slf, _ = slf_records(assign)
    slf.to_csv(OUT / "inat_slf_obs.csv", index=False)
    cov, _ = static_covariates(towns, assign)
    first = slf.groupby("idx").created_year.min()
    cov["inat_first_year"] = cov.idx.map(first).astype("Int64")
    cov["inat_total"] = cov.idx.map(slf.groupby("idx").size()).fillna(0).astype(int)
    cov.to_csv(OUT / "town_covariates.csv", index=False)
    panel = build_panel(towns, edges, slf)
    panel.to_csv(OUT / "panel.csv", index=False)

if __name__ == "__main__":
    main()
