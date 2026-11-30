from __future__ import annotations

import os

for _v in ("VECLIB_MAXIMUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_v, "4")

import argparse
import pickle
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import sdm_common as C
import sdm_data as D
import sdm_gbm as G
from sdm_maxent import FeatureSpace, MaxEnt, test_gain

REGMULTS = (64.0, 32.0, 16.0, 8.0, 4.0, 2.0, 1.0, 0.5)


def feature_space() -> FeatureSpace:
    cont = [c for c, (k, _) in D.COVARIATES.items() if k == "continuous"]
    return FeatureSpace(cont, {"wetland": [0, 1], "landcover": list(range(len(D.LANDCOVER_NAMES)))})


def with_presences(B: pd.DataFrame, P: pd.DataFrame) -> pd.DataFrame:
    return pd.concat([B, P[~P["obs_id"].isin(B["obs_id"])]], ignore_index=True)


def maxent_path(P: pd.DataFrame, B: pd.DataFrame) -> dict[float, MaxEnt]:
    Bf = with_presences(B, P)
    Xp, Xb = D.model_matrix(P), D.model_matrix(Bf)
    space = feature_space().fit({c: np.concatenate([Xp[c], Xb[c]]) for c in Xp})
    F = (space.transform(Xp), space.transform(Xb))
    path, beta = {}, None
    for rm in REGMULTS:
        m = MaxEnt(space, regmult=rm).fit(Xp, Xb, beta0=beta, F_cache=F)
        path[rm], beta = m, m.beta
    return path


def maxent_gains(path: dict[float, MaxEnt], Pt: pd.DataFrame, Bt: pd.DataFrame) -> dict[float, float]:
    Xp, Xb = D.model_matrix(Pt), D.model_matrix(Bt)
    return {rm: test_gain(m.eta(Xp), m.eta(Xb)) for rm, m in path.items()}


def gbm_staged_gains(species, P, B, Pt, Bt, seed=0) -> dict[int, float]:
    m = G.GBM(species, n_iter=max(G.ITERATIONS), seed=seed).fit(P, with_presences(B, P))
    want = set(G.ITERATIONS)
    Xp, Xb = G.matrix(Pt), G.matrix(Bt)
    gains = {}
    for i, (ep, eb) in enumerate(zip(m.staged_eta(Xp), m.staged_eta(Xb)), start=1):
        if i in want:
            gains[i] = test_gain(ep, eb)
    return gains


def select(gain_tables: list[dict]) -> tuple[object, dict]:
    keys = list(gain_tables[0])
    mean = {k: float(np.mean([t[k] for t in gain_tables])) for k in keys}
    return max(mean, key=mean.get), mean


def run_species(species: str) -> None:
    t0 = time.time()
    d = D.load()
    P, B = d.presence[species], d.background
    folds = range(D.N_FOLDS)
    outer_gain_me, outer_gain_gb = [], []
    for k in folds:
        train = [j for j in folds if j != k]
        tr = lambda df, fs: df[df["fold"].isin(fs)]
        Ptr, Btr = tr(P, train), tr(B, train)
        Pk, Bk = tr(P, [k]), tr(B, [k])
        path = maxent_path(Ptr, Btr)
        outer_gain_me.append(maxent_gains(path, Pk, Bk))
        outer_gain_gb.append(gbm_staged_gains(species, Ptr, Btr, Pk, Bk))
    rm_final, gain_me = select(outer_gain_me)
    it_final, gain_gb = select(outer_gain_gb)
    path = maxent_path(P, B)
    final = {"maxent": path[rm_final],
             "gbm": G.GBM(species, n_iter=it_final).fit(P, with_presences(B, P)),
             "regmult": rm_final, "gbm_iter": int(it_final),
             "cv_gain_maxent": gain_me, "cv_gain_gbm": {int(k): v for k, v in gain_gb.items()}}
    C.CV_DIR.mkdir(parents=True, exist_ok=True)
    with open(C.CV_DIR / f"models_{species}.pkl", "wb") as f:
        pickle.dump(final, f)
    print(f"{species}: done in {(time.time() - t0) / 60:.1f} min; final regmult {rm_final}, gbm {it_final} it",
          flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--species", nargs="*", default=list(C.SPECIES))
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    with ProcessPoolExecutor(min(a.workers, len(a.species)), mp_context=C.SPAWN) as pool:
        for r in pool.map(run_species, a.species):
            pass
