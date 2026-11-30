from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

import sdm_common as C
import sdm_sources

THIN_CELLS = 5
BLOCK_M = 500.0
N_FOLDS = 5
FOLD_SEED = 20261012
N_ASSIGN = 2000

COVARIATES = {
    "canopy_cover": ("continuous", "identity"),
    "canopy_height_10m": ("continuous", "identity"),
    "edge_signed_m": ("continuous", "identity"),
    "dist_water_m": ("continuous", "log1p"),
    "dist_path_m": ("continuous", "log1p"),
    "dist_road_m": ("continuous", "log1p"),
    "dist_building_m": ("continuous", "log1p"),
    "impervious_250m": ("continuous", "identity"),
    "slope_deg": ("continuous", "identity"),
    "twi": ("continuous", "identity"),
    "wetland": ("categorical", None),
    "landcover": ("categorical", None),
}
LANDCOVER_GROUPS = {
    "impervious": (2, 20, 0),
    "developed_open": (5,),
    "open_field": (6, 7, 8),
    "deciduous": (9,),
    "evergreen": (10,),
    "scrub_shrub": (12,),
    "forested_wetland": (13,),
    "open_wetland": (14, 15, 21, 22),
}
LANDCOVER_CODE = {code: i for i, codes in enumerate(LANDCOVER_GROUPS.values()) for code in codes}
LANDCOVER_NAMES = list(LANDCOVER_GROUPS)


def landcover_group(codes: np.ndarray) -> np.ndarray:
    lut = np.zeros(256, np.int16)
    for code, g in LANDCOVER_CODE.items():
        lut[code] = g
    return lut[np.asarray(codes, np.int64)]


def raw_covariates(rows: np.ndarray, cols: np.ndarray) -> pd.DataFrame:
    df = pd.DataFrame({name: np.asarray(C.load_band(name)[rows, cols])
                       for name in sorted(set(COVARIATES))})
    df["landcover"] = landcover_group(df["landcover"].to_numpy())
    return df


def model_matrix(df: pd.DataFrame) -> dict[str, np.ndarray]:
    out = {}
    for c, (kind, tf) in COVARIATES.items():
        v = df[c].to_numpy()
        out[c] = np.log1p(np.maximum(v, 0)) if tf == "log1p" else v.astype(np.float64)
    return out


@dataclass
class Data:
    background: pd.DataFrame
    presence: dict[str, pd.DataFrame]


def _sites(gdf, mask=None) -> pd.DataFrame:
    g = C.town_grid()
    sub = gdf if mask is None else gdf[mask]
    x, y = sub.geometry.x.to_numpy(), sub.geometry.y.to_numpy()
    col = np.floor((x - g.x0) / g.cell).astype(np.int64)
    row = np.floor((g.y0 - y) / g.cell).astype(np.int64)
    df = pd.DataFrame({"obs_id": sub["obs_id"].to_numpy(), "user_id": sub["user_id"].to_numpy(),
                       "row": row, "col": col, "x": x, "y": y})
    df["site"] = (row // THIN_CELLS) * (g.width // THIN_CELLS + 1) + col // THIN_CELLS
    df = df.sort_values("obs_id")
    n_records = df.groupby("site").size()
    n_users = df.groupby("site")["user_id"].nunique()
    df = df.drop_duplicates("site", keep="first").set_index("site")
    df["n_records"], df["n_users"] = n_records, n_users
    return df.reset_index()


def _block(row: np.ndarray, col: np.ndarray) -> np.ndarray:
    b = int(BLOCK_M / C.CELL_M)
    ncols = C.town_grid().width // b + 1
    return (row // b) * ncols + col // b


def _assign_folds(bg_blocks: np.ndarray, pres_blocks: dict[str, np.ndarray]) -> pd.DataFrame:
    blocks = np.unique(np.concatenate([bg_blocks, *pres_blocks.values()]))
    rng = np.random.default_rng(FOLD_SEED)
    counts = [pd.Series(bg_blocks).value_counts()] + [pd.Series(v).value_counts() for v in pres_blocks.values()]
    counts = np.stack([c.reindex(blocks, fill_value=0).to_numpy() for c in counts])
    best, best_score = None, np.inf
    for _ in range(N_ASSIGN):
        fold = rng.permutation(np.arange(blocks.size) % N_FOLDS)
        per = np.stack([counts[:, fold == k].sum(axis=1) for k in range(N_FOLDS)], axis=1)
        score = (per.std(axis=1) / per.mean(axis=1)).max()
        if score < best_score:
            best, best_score = fold, score
    return pd.DataFrame({"block": blocks, "fold": best}), float(best_score)


def build() -> Data:
    recs, rsum = sdm_sources.records()
    bg = _sites(recs)
    pres = {s: _sites(recs, recs[s].to_numpy()) for s in C.SPECIES}
    extra = pd.concat([p[~p["site"].isin(bg["site"])] for p in pres.values()]).drop_duplicates("site")
    bg = pd.concat([bg, extra], ignore_index=True)
    frames = {"background": bg, **pres}
    for name, df in frames.items():
        cov = raw_covariates(df["row"].to_numpy(), df["col"].to_numpy())
        for c in cov:
            df[c] = cov[c].to_numpy()
        df["block"] = _block(df["row"].to_numpy(), df["col"].to_numpy())
    blocks, imbalance = _assign_folds(bg["block"].to_numpy(), {s: p["block"].to_numpy() for s, p in pres.items()})
    fold_of = dict(zip(blocks["block"], blocks["fold"]))
    for df in frames.values():
        df["fold"] = df["block"].map(fold_of).fillna(-1).astype(int)
    return Data(bg, pres)


def save(d: Data) -> None:
    C.CV_DIR.mkdir(parents=True, exist_ok=True)
    d.background.to_parquet(C.CV_DIR / "background.parquet")
    for s, p in d.presence.items():
        p.to_parquet(C.CV_DIR / f"presence_{s}.parquet")


def load() -> Data:
    pres = {s: pd.read_parquet(C.CV_DIR / f"presence_{s}.parquet") for s in C.SPECIES}
    return Data(pd.read_parquet(C.CV_DIR / "background.parquet"), pres)


if __name__ == "__main__":
    d = build()
    save(d)
