from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import predictions as P
from common import GROUPS, HARM_GROUPS, ClassRegistry
from datasets import load_index
from metrics import cluster_ratio_ci

ACTIONS = ("dont_pull", "inspect", "pull", "other_invasive")
DONT, INSPECT, PULL, OTHER = 0, 1, 2, 3


def class_scores(probs: np.ndarray, method: str) -> np.ndarray:
    if method == "lac":
        return 1.0 - probs
    raise ValueError(method)


def conformal_quantile(scores: np.ndarray, alpha: float) -> float:
    n = len(scores)
    k = math.ceil((n + 1) * (1 - alpha) - 1e-9)
    return float(np.sort(scores)[k - 1]) if 1 <= k <= n else math.inf


def pac_quantile(scores: np.ndarray, alpha: float, delta: float) -> float:
    from scipy.stats import beta
    n = len(scores)
    k = np.arange(1, n + 1)
    ok = beta.cdf(alpha, n - k + 1, k) >= 1 - delta
    return float(np.sort(scores)[k[ok][0] - 1]) if ok.any() else math.inf


def min_class_n(alpha: float) -> int:
    return math.ceil((1 - alpha) / alpha - 1e-9)


@dataclass
class SetPredictor:
    method: str
    mondrian: bool
    alpha: float
    q: np.ndarray = field(default_factory=lambda: np.zeros(0))

    def _scores(self, probs: np.ndarray) -> np.ndarray:
        return class_scores(probs, self.method)

    def fit(self, probs: np.ndarray, y: np.ndarray) -> "SetPredictor":
        true = self._scores(probs)[np.arange(len(y)), y]
        n_classes = probs.shape[1]
        if self.mondrian:
            self.q = np.array([conformal_quantile(true[y == c], self.alpha) for c in range(n_classes)])
        else:
            self.q = np.full(n_classes, conformal_quantile(true, self.alpha))
        return self


def shipped_set_thresholds(probs: np.ndarray, y: np.ndarray, alpha: float) -> np.ndarray:
    marginal = SetPredictor("lac", False, alpha).fit(probs, y).q
    mondrian = SetPredictor("lac", True, alpha).fit(probs, y).q
    enough = np.bincount(y, minlength=probs.shape[1]) >= min_class_n(alpha)
    return np.where(enough, mondrian, marginal)


def lac_sets(probs: np.ndarray, qhat: np.ndarray) -> np.ndarray:
    sets = (1.0 - probs) <= qhat[None, :]
    sets[np.arange(len(probs)), probs.argmax(1)] = True
    return sets


def target_mass(probs: np.ndarray, target_mask: np.ndarray) -> np.ndarray:
    return probs[:, target_mask].astype(np.float64).sum(1)


@dataclass
class PullRule:
    alpha: float = 0.01
    mode: str = "marginal"
    delta: float = 0.1
    tau: float = math.inf
    n0: int = 0

    def fit(self, s: np.ndarray, y: np.ndarray, registry: ClassRegistry) -> "PullRule":
        groups = np.array(registry.groups)[y]
        h0 = np.isin(groups, HARM_GROUPS)
        self.n0 = int(h0.sum())
        self.tau = conformal_quantile(s[h0], self.alpha)
        if self.mode == "pac":
            self.tau = pac_quantile(s[h0], self.alpha, self.delta)
        return self


def decide(probs: np.ndarray, pull: np.ndarray, sets: np.ndarray, registry: ClassRegistry,
           gate_ok: np.ndarray | None = None) -> np.ndarray:
    top = probs.argmax(1)
    target, other, null = registry.target_mask, registry.mask("invasive_other"), registry.harm_mask
    in_set = probs * sets
    m_target, m_other, m_null = (in_set[:, m].sum(1) for m in (target, other, null))
    is_pull = pull & ~other[top]
    is_other = other[top] | ((m_other >= m_target) & (m_other >= m_null))
    is_dont = null[top] | (m_null >= m_target)
    action = np.select([is_pull, is_other, is_dont], [PULL, OTHER, DONT], default=INSPECT)
    if gate_ok is not None:
        action = np.where((action == PULL) & ~np.asarray(gate_ok, bool), INSPECT, action)
    return action


def decision_metrics(actions: np.ndarray, y: np.ndarray, observers: np.ndarray, registry: ClassRegistry,
                     n_boot: int = 2000) -> dict:
    groups = np.array(registry.groups)[y]
    h0, target = np.isin(groups, HARM_GROUPS), groups == "target"
    pull, dont, insp = actions == PULL, actions == DONT, actions == INSPECT
    per_class = {}
    for c in np.flatnonzero(registry.harm_mask):
        in_c = y == c
        if in_c.any():
            per_class[registry.keys[c]] = {"n": int(in_c.sum()), "pull": int(pull[in_c].sum()),
                                           "rate": cluster_ratio_ci(pull & in_c, in_c, observers, 1000)}
    by_true_group = {}
    for name, m in (("target", target), ("nontarget", h0), ("invasive_other", groups == "invasive_other")):
        by_true_group[name] = {"n": int(m.sum()), **{a: cluster_ratio_ci((actions == i) & m, m, observers, n_boot)
                                                     for i, a in enumerate(ACTIONS)}}
    return {
        "by_true_group": by_true_group,
        "p_pull_given_nontarget": cluster_ratio_ci(pull & h0, h0, observers, n_boot),
        "p_pull_given_target": cluster_ratio_ci(pull & target, target, observers, n_boot),
        "p_dont_pull_given_target": cluster_ratio_ci(dont & target, target, observers, n_boot),
        "inspect_rate": cluster_ratio_ci(insp, np.ones_like(insp), observers, n_boot),
        "observed_fdr_among_pulls": float((pull & h0).sum() / max(pull.sum(), 1)),
        "n_pull": int(pull.sum()), "n_nontarget": int(h0.sum()), "n_target": int(target.sum()),
        "by_group": {g: {a: float((actions[groups == g] == i).mean()) for i, a in enumerate(ACTIONS)}
                     for g in GROUPS if (groups == g).any()},
        "nontarget_class_pull": per_class,
    }


def load_split(model: str, split: str) -> tuple[P.Predictions, np.ndarray, pd.DataFrame]:
    preds, probs = P.calibrated_probs(model, split)
    frame = load_index([split]).set_index("photo_id").loc[preds.photo_id].reset_index()
    return preds, probs.astype(np.float64), frame


def ma_block_calibration(s: np.ndarray, y: np.ndarray, frame: pd.DataFrame, registry: ClassRegistry,
                         alpha: float, mode: str = "marginal", n_folds: int = 5, block_deg: float = 0.25,
                         seed: int = 0, probs: np.ndarray | None = None, sets: np.ndarray | None = None,
                         gate_ok: np.ndarray | None = None) -> dict:
    blocks = (np.floor(frame["lat"] / block_deg).astype(int).astype(str) + "_"
              + np.floor(frame["lng"] / block_deg).astype(int).astype(str)).to_numpy()
    uniq = np.unique(blocks)
    fold_of = dict(zip(np.random.default_rng(seed).permutation(uniq), np.arange(len(uniq)) % n_folds))
    fold = np.array([fold_of[b] for b in blocks])
    observers = frame["observer"].to_numpy()
    h0 = np.isin(np.array(registry.groups)[y], HARM_GROUPS)
    target = np.array(registry.groups)[y] == "target"
    pull = np.zeros(len(y), bool)
    folds = []
    for k in range(n_folds):
        test = fold == k
        cal = ~test & ~np.isin(observers, observers[test])
        tau = PullRule(alpha=alpha, mode=mode).fit(s[cal], y[cal], registry).tau
        pull[test] = s[test] > tau
        folds.append({"fold": k, "n_cal_nontarget": int((cal & h0).sum()), "tau": tau, "n_test": int(test.sum())})
    raw_pull = pull.copy()
    if gate_ok is not None:
        pull &= np.asarray(gate_ok, bool)
    for f in folds:
        f["p_pull_given_nontarget"] = float(pull[(fold == f["fold"]) & h0].mean())
    per_class = {}
    for c in np.flatnonzero(registry.harm_mask):
        is_c = y == c
        if is_c.any():
            per_class[registry.keys[c]] = {"n": int(is_c.sum()), "rate": cluster_ratio_ci(pull & is_c, is_c, observers)}
    out = {"n_blocks": int(len(uniq)), "folds": folds,
           "p_pull_given_nontarget": cluster_ratio_ci(pull & h0, h0, observers),
           "p_pull_given_target": cluster_ratio_ci(pull & target, target, observers),
           "observed_fdr_among_pulls": float((pull & h0).sum() / max(pull.sum(), 1)),
           "nontarget_class_pull": per_class}
    if probs is not None and sets is not None:
        out["decisions"] = decision_metrics(decide(probs, raw_pull, sets, registry, gate_ok), y, observers, registry)
    return out
