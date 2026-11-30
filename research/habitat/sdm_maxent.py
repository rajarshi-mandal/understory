from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp

N_KNOTS = 50
LQ_TABLE = ([0, 10, 17, 30, 100], [1.3, 0.8, 0.5, 0.25, 0.05])
HINGE_TABLE = ([0, 1], [0.5, 0.5])
CAT_TABLE = ([0, 10, 17], [0.65, 0.5, 0.25])


@dataclass
class FeatureSpace:
    continuous: list[str]
    categorical: dict[str, list]
    lo: dict[str, float] = field(default_factory=dict)
    hi: dict[str, float] = field(default_factory=dict)

    def fit(self, X: dict[str, np.ndarray]) -> "FeatureSpace":
        for c in self.continuous:
            self.lo[c], self.hi[c] = float(np.min(X[c])), float(np.max(X[c]))
        return self

    @property
    def names(self) -> list[tuple[str, str, float]]:
        out = []
        t = np.linspace(0, 1, N_KNOTS)
        for c in self.continuous:
            out += [(c, "linear", np.nan), (c, "quadratic", np.nan)]
            out += [(c, "hinge_fwd", k) for k in t[:-1]] + [(c, "hinge_rev", k) for k in t[1:]]
        for c, levels in self.categorical.items():
            out += [(c, "categorical", lv) for lv in levels]
        return out

    def scaled(self, c: str, x: np.ndarray) -> np.ndarray:
        span = self.hi[c] - self.lo[c]
        return np.clip((np.asarray(x, np.float64) - self.lo[c]) / (span if span > 0 else 1.0), 0.0, 1.0)

    def column(self, x_cov: np.ndarray, kind: str, knot: float, c: str) -> np.ndarray:
        if kind == "categorical":
            return (np.asarray(x_cov) == knot).astype(np.float64)
        s = self.scaled(c, x_cov)
        if kind == "linear":
            return s
        if kind == "quadratic":
            return s * s
        if kind == "hinge_fwd":
            return np.clip((s - knot) / (1.0 - knot), 0.0, 1.0)
        return np.clip(s / knot, 0.0, 1.0)

    def transform(self, X: dict[str, np.ndarray], columns: list[int] | None = None) -> np.ndarray:
        names = self.names
        idx = range(len(names)) if columns is None else columns
        n = len(next(iter(X.values())))
        F = np.empty((n, len(idx)))
        for j, k in enumerate(idx):
            c, kind, knot = names[k]
            F[:, j] = self.column(X[c], kind, knot, c)
        return F


def regularization(F_presence: np.ndarray, F_all: np.ndarray, names, regmult: float = 1.0) -> np.ndarray:
    n = F_presence.shape[0]
    sd = F_presence.std(axis=0, ddof=1) if n > 1 else np.zeros(F_presence.shape[1])
    kinds = np.array([k for _, k, _ in names])
    beta = np.empty(len(names))
    for kind, table in (("hinge", HINGE_TABLE), ("categorical", CAT_TABLE)):
        m = np.char.startswith(kinds, kind)
        beta[m] = np.interp(n, *table)
    lq = np.isin(kinds, ["linear", "quadratic"])
    beta[lq] = np.interp(n, *LQ_TABLE)
    hinge = np.char.startswith(kinds, "hinge")
    hingemin = np.where(hinge, 0.5 * np.maximum(sd, 1 / np.sqrt(n)) / np.sqrt(n), 0.0)
    rng = F_all.max(axis=0) - F_all.min(axis=0)
    lam = np.maximum.reduce([0.001 * rng, hingemin, beta * sd / np.sqrt(n)])
    return regmult * lam


@dataclass
class MaxEnt:
    space: FeatureSpace
    regmult: float = 1.0
    beta: np.ndarray | None = None
    active: np.ndarray | None = None
    log_norm: float = 0.0
    entropy: float = 0.0
    n_background: int = 0
    kkt: float = np.nan
    n_iter: int = 0

    def fit(self, Xp: dict, Xb: dict, beta0: np.ndarray | None = None, F_cache=None) -> "MaxEnt":
        if F_cache is None:
            all_X = {c: np.concatenate([Xp[c], Xb[c]]) for c in Xp}
            self.space.fit(all_X)
            Fp, Fb = self.space.transform(Xp), self.space.transform(Xb)
        else:
            Fp, Fb = F_cache
        names = self.space.names
        lam = regularization(Fp, np.vstack([Fp, Fb]), names, self.regmult)
        mean_p = Fp.mean(axis=0)
        p = Fb.shape[1]

        def fun(z):
            b = z[:p] - z[p:]
            eta = Fb @ b
            lse = logsumexp(eta)
            w = np.exp(eta - lse)
            g = Fb.T @ w - mean_p
            f = -mean_p @ b + lse + lam @ (z[:p] + z[p:])
            return f, np.concatenate([g + lam, -g + lam])

        z0 = np.zeros(2 * p) if beta0 is None else np.concatenate([np.maximum(beta0, 0), np.maximum(-beta0, 0)])
        res = minimize(fun, z0, jac=True, method="L-BFGS-B", bounds=[(0, None)] * (2 * p),
                       options={"maxiter": 20000, "maxcor": 30, "ftol": 1e-13, "gtol": 1e-9})
        b = res.x[:p] - res.x[p:]
        b[np.abs(b) < 1e-12] = 0.0
        self.beta, self.n_iter = b, int(res.nit)
        eta = Fb @ b
        self.log_norm = float(logsumexp(eta))
        w = np.exp(eta - self.log_norm)
        self.entropy = float(-(w[w > 0] * np.log(w[w > 0])).sum())
        self.n_background = Fb.shape[0]
        g = Fb.T @ w - mean_p
        nz = b != 0
        viol = np.where(nz, np.abs(g + np.sign(b) * lam), np.maximum(np.abs(g) - lam, 0))
        self.kkt = float(viol.max() / max(lam.max(), 1e-12))
        self.active = np.flatnonzero(nz)
        return self

    def eta(self, X: dict) -> np.ndarray:
        if self.active.size == 0:
            return np.zeros(len(next(iter(X.values()))))
        F = self.space.transform(X, columns=list(self.active))
        return F @ self.beta[self.active]

    def link(self, X: dict) -> np.ndarray:
        return self.entropy + self.eta(X) - self.log_norm

    def cloglog(self, X: dict) -> np.ndarray:
        return -np.expm1(-np.exp(self.link(X)))


def test_gain(eta_p: np.ndarray, eta_b: np.ndarray) -> float:
    return float(eta_p.mean() - (logsumexp(eta_b) - np.log(eta_b.size)))
