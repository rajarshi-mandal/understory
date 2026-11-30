from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ..settings import REPO_ROOT

CLASSES_JSON = REPO_ROOT / "data" / "vision" / "classes.json"
DECISION_RULE_VERSION = 3
ACTIONS = ("dont_pull", "inspect", "pull", "other_invasive")
DONT, INSPECT, PULL, OTHER = 0, 1, 2, 3
NULL_GROUPS = ("lookalike", "native_background")
OUT_OF_TAXONOMY = {"other_native": "native_background", "other_invasive": "invasive_other"}


@dataclass(frozen=True)
class ClassRegistry:
    keys: tuple[str, ...]
    groups: tuple[str, ...]

    @classmethod
    def load(cls, path: Path = CLASSES_JSON) -> ClassRegistry:
        rows = json.loads(path.read_text())["classes"]
        return cls(tuple(r["key"] for r in rows), tuple(r["group"] for r in rows))

    def __len__(self) -> int:
        return len(self.keys)

    def index(self, key: str) -> int:
        return self.keys.index(key)

    @property
    def target_mask(self) -> np.ndarray:
        return np.array([g == "target" for g in self.groups])

    @property
    def invasive_other_mask(self) -> np.ndarray:
        return np.array([g == "invasive_other" for g in self.groups])

    @property
    def null_mask(self) -> np.ndarray:
        return np.array([g in NULL_GROUPS for g in self.groups])

    def group_of(self, label: str) -> str | None:
        if label in OUT_OF_TAXONOMY:
            return OUT_OF_TAXONOMY[label]
        return self.groups[self.keys.index(label)] if label in self.keys else None

    def is_label(self, label: str) -> bool:
        return label in self.keys or label in OUT_OF_TAXONOMY

    def is_target(self, label: str | None) -> bool:
        return label is not None and self.group_of(label) == "target"

    def is_other_invasive(self, label: str | None) -> bool:
        return label is not None and self.group_of(label) == "invasive_other"


@dataclass(frozen=True)
class DecisionRule:
    alpha: float
    pull_threshold: float
    qhat: np.ndarray
    pull_mode: str = "marginal"

    @classmethod
    def from_deploy(cls, deploy: dict[str, Any], registry: ClassRegistry) -> DecisionRule:
        qhat = np.full(len(registry), float(deploy["qhat"]))
        for key, q in (deploy.get("class_qhat") or {}).items():
            if key in registry.keys:
                qhat[registry.index(key)] = float(q)
        return cls(alpha=float(deploy["alpha"]), pull_threshold=float(deploy["pull_threshold"]), qhat=qhat,
                   pull_mode=str(deploy.get("pull_mode") or "marginal"))


def target_mass(probs: np.ndarray, target_mask: np.ndarray) -> np.ndarray:
    return probs[:, target_mask].astype(np.float64).sum(1)


def lac_sets(probs: np.ndarray, qhat: np.ndarray) -> np.ndarray:
    sets = (1.0 - probs) <= qhat[None, :]
    sets[np.arange(len(probs)), probs.argmax(1)] = True
    return sets


def decide(probs: np.ndarray, pull: np.ndarray, sets: np.ndarray, registry: ClassRegistry,
           gate_ok: np.ndarray | None = None) -> np.ndarray:
    top = probs.argmax(1)
    target, other, null = registry.target_mask, registry.invasive_other_mask, registry.null_mask
    in_set = probs * sets
    m_target, m_other, m_null = (in_set[:, m].sum(1) for m in (target, other, null))
    is_pull = pull & ~other[top]
    is_other = other[top] | ((m_other >= m_target) & (m_other >= m_null))
    is_dont = null[top] | (m_null >= m_target)
    action = np.select([is_pull, is_other, is_dont], [PULL, OTHER, DONT], default=INSPECT)
    if gate_ok is not None:
        action = np.where((action == PULL) & ~np.asarray(gate_ok, bool), INSPECT, action)
    return action


def photo_actions(probs: np.ndarray, registry: ClassRegistry, rule: DecisionRule,
                  gate_ok: np.ndarray | None = None) -> list[str]:
    pull = target_mass(probs, registry.target_mask) > rule.pull_threshold
    return [ACTIONS[a] for a in decide(probs, pull, lac_sets(probs, rule.qhat), registry, gate_ok)]


def suggest(probs: np.ndarray, registry: ClassRegistry, rule: DecisionRule | None,
            gate: list[str] | None = None, retake_hint: str | None = None) -> dict[str, Any]:
    mean = probs.mean(0)
    ranked = np.argsort(-mean, kind="stable")
    top = int(ranked[0])
    suggestion: dict[str, Any] = {
        "top": [{"species": registry.keys[i], "p": round(float(mean[i]), 4)} for i in ranked[:3]],
        "confidence": round(float(mean[top]), 4),
        "n_photos": int(len(probs)),
        "photo_top1": [registry.keys[i] for i in probs.argmax(1)],
    }
    if rule is None:
        suggestion["decision"] = {"action": "uncalibrated", "label": registry.keys[top]}
        return suggestion
    mask, invasive = registry.target_mask, registry.invasive_other_mask
    passing = (target_mass(probs, mask) > rule.pull_threshold) & ~invasive[probs.argmax(1)]
    inside = np.ones(len(probs), bool) if gate is None else np.array([not reason for reason in gate])
    sets = lac_sets(mean[None, :], rule.qhat)
    action = int(decide(mean[None, :], np.array([bool(passing.all() and inside.any())]), sets, registry)[0])
    retake = False
    if action != PULL and passing.all() and not inside.any():
        retake = int(decide(mean[None, :], np.array([True]), sets, registry)[0]) == PULL
        action = INSPECT if retake else action
    if action == PULL:
        label = next(i for i in ranked if mask[i])
    elif action == OTHER:
        label = next(i for i in ranked if sets[0, i] and invasive[i])
    else:
        label = top
    suggestion["decision"] = {
        "action": ACTIONS[action],
        "label": registry.keys[label],
        "alpha": rule.alpha,
        "tau": round(rule.pull_threshold, 6),
        "pull_mode": rule.pull_mode,
        "p_target": round(float(mean[mask].sum()), 4),
        "photos_passing": int(passing.sum()),
        "pred_set": [registry.keys[i] for i in np.flatnonzero(sets[0])],
        "rule": "every photo must pass the PULL test, and at least one must be inside the capture gate",
    }
    if gate is not None:
        outside = [reason for reason in gate if reason]
        suggestion["decision"]["photos_outside_gate"] = len(outside)
        if retake:
            suggestion["decision"]["reason"] = "retake"
            suggestion["decision"]["retake"] = {"why": sorted(set(outside)), "hint": retake_hint or ""}
    return suggestion
