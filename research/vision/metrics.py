from __future__ import annotations

import numpy as np


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    z = logits / temperature
    z = z - z.max(-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(-1, keepdims=True)


def confusion(y: np.ndarray, pred: np.ndarray, n_classes: int) -> np.ndarray:
    return np.bincount(y * n_classes + pred, minlength=n_classes * n_classes).reshape(n_classes, n_classes)


def per_class_recall(y: np.ndarray, pred: np.ndarray, n_classes: int) -> np.ndarray:
    cm = confusion(y, pred, n_classes)
    support = cm.sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(support > 0, np.diag(cm) / support, np.nan)


def macro_f1(y: np.ndarray, pred: np.ndarray, n_classes: int) -> float:
    cm = confusion(y, pred, n_classes)
    tp = np.diag(cm).astype(float)
    support, predicted = cm.sum(1), cm.sum(0)
    with np.errstate(invalid="ignore", divide="ignore"):
        f1 = np.where(support + predicted > 0, 2 * tp / (support + predicted), 0.0)
    return float(f1[support > 0].mean())


def nll(probs: np.ndarray, y: np.ndarray) -> float:
    return float(-np.log(np.clip(probs[np.arange(len(y)), y], 1e-12, None)).mean())


def reliability(probs: np.ndarray, y: np.ndarray, n_bins: int = 15) -> dict[str, np.ndarray | float]:
    conf = probs.max(1)
    correct = (probs.argmax(1) == y).astype(float)
    bins = np.minimum((conf * n_bins).astype(int), n_bins - 1)
    count = np.bincount(bins, minlength=n_bins)
    acc = np.bincount(bins, weights=correct, minlength=n_bins) / np.maximum(count, 1)
    mean_conf = np.bincount(bins, weights=conf, minlength=n_bins) / np.maximum(count, 1)
    ece = float((count / len(y) * np.abs(acc - mean_conf)).sum())
    return {"ece": ece, "count": count, "accuracy": acc, "confidence": mean_conf}


def cluster_ratio_ci(num: np.ndarray, den: np.ndarray, cluster: np.ndarray, n_boot: int = 2000,
                     level: float = 0.95, seed: int = 0) -> tuple[float, float, float]:
    num, den = np.asarray(num, float), np.asarray(den, float)
    if den.sum() == 0:
        return float("nan"), float("nan"), float("nan")
    _, inv = np.unique(cluster, return_inverse=True)
    n_c = inv.max() + 1
    num_c = np.bincount(inv, weights=num, minlength=n_c)
    den_c = np.bincount(inv, weights=den, minlength=n_c)
    rng = np.random.default_rng(seed)
    w = rng.multinomial(n_c, np.full(n_c, 1.0 / n_c), size=n_boot).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        boot = (w @ num_c) / (w @ den_c)
    lo, hi = np.nanquantile(boot, [(1 - level) / 2, (1 + level) / 2])
    return float(num.sum() / den.sum()), float(lo), float(hi)


def summary(logits_or_probs: np.ndarray, y: np.ndarray, n_classes: int, is_probs: bool = False) -> dict[str, float]:
    probs = logits_or_probs if is_probs else softmax(logits_or_probs)
    pred = probs.argmax(1)
    return {
        "n": int(len(y)),
        "top1": float((pred == y).mean()),
        "macro_f1": macro_f1(y, pred, n_classes),
        "balanced_acc": float(np.nanmean(per_class_recall(y, pred, n_classes))),
        "nll": nll(probs, y),
        "ece": reliability(probs, y)["ece"],
    }
