from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.special import logsumexp
from sklearn.ensemble import HistGradientBoostingClassifier

from sdm_data import COVARIATES

FEATURES = list(COVARIATES)
CATEGORICAL = [c for c, (kind, _) in COVARIATES.items() if kind == "categorical"]
ITERATIONS = (5, 10, 25, 50, 100, 150, 200, 300, 400, 600, 800, 1000)
PARAMS = dict(learning_rate=0.01, max_leaf_nodes=8, min_samples_leaf=20, l2_regularization=1.0,
              max_features=0.8, class_weight="balanced", early_stopping=False)

MONOTONE = {
    "oriental_bittersweet": {"dist_road_m": -1, "dist_path_m": -1},
    "burning_bush": {"dist_building_m": -1},
    "knotweed": {"dist_water_m": -1, "dist_road_m": -1, "canopy_cover": -1},
    "tree_of_heaven": {"canopy_cover": -1, "dist_road_m": -1, "impervious_250m": +1},
}


def matrix(df) -> np.ndarray:
    return np.column_stack([df[c].to_numpy(np.float64) for c in FEATURES])


@dataclass
class GBM:
    species: str
    n_iter: int = 200
    seed: int = 0
    model: HistGradientBoostingClassifier | None = None
    log_norm: float = 0.0
    entropy: float = 0.0

    def _estimator(self, n_iter: int) -> HistGradientBoostingClassifier:
        mono = MONOTONE[self.species]
        cst = [mono.get(c, 0) for c in FEATURES]
        cat = [c in CATEGORICAL for c in FEATURES]
        return HistGradientBoostingClassifier(max_iter=n_iter, monotonic_cst=cst, categorical_features=cat,
                                              random_state=self.seed, **PARAMS)

    def fit(self, dfp, dfb) -> "GBM":
        X = np.vstack([matrix(dfp), matrix(dfb)])
        y = np.r_[np.ones(len(dfp)), np.zeros(len(dfb))]
        self.model = self._estimator(self.n_iter).fit(X, y)
        eta_b = self.model.decision_function(matrix(dfb))
        self.log_norm = float(logsumexp(eta_b))
        w = np.exp(eta_b - self.log_norm)
        self.entropy = float(-(w[w > 0] * np.log(w[w > 0])).sum())
        return self

    def staged_eta(self, X: np.ndarray):
        return self.model.staged_decision_function(X)

    def eta(self, X: np.ndarray) -> np.ndarray:
        return self.model.decision_function(X)

    def link(self, X: np.ndarray) -> np.ndarray:
        return self.entropy + self.eta(X) - self.log_norm

    def cloglog(self, X: np.ndarray) -> np.ndarray:
        return -np.expm1(-np.exp(self.link(X)))
