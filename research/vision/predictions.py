from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import torch

from common import PREDICTIONS, write_json
from metrics import softmax


@dataclass
class Predictions:
    photo_id: np.ndarray
    label: np.ndarray
    logits: np.ndarray

    def probs(self, temperature: float = 1.0) -> np.ndarray:
        return softmax(self.logits, temperature)


def save(model: str, split: str, p: Predictions) -> None:
    out = PREDICTIONS / model
    out.mkdir(parents=True, exist_ok=True)
    np.savez(out / f"{split}.npz", photo_id=p.photo_id, label=p.label, logits=p.logits.astype(np.float32))


def load(model: str, split: str) -> Predictions:
    with np.load(PREDICTIONS / model / f"{split}.npz") as z:
        return Predictions(z["photo_id"], z["label"], z["logits"])


def meta(model: str) -> dict:
    path = PREDICTIONS / model / "meta.json"
    return json.loads(path.read_text()) if path.exists() else {}


def update_meta(model: str, **fields) -> None:
    write_json(PREDICTIONS / model / "meta.json", meta(model) | fields)


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    z = torch.as_tensor(logits, dtype=torch.float64)
    t = torch.as_tensor(y, dtype=torch.long)
    log_t = torch.zeros(1, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([log_t], lr=0.5, max_iter=200, line_search_fn="strong_wolfe")

    def closure() -> torch.Tensor:
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(z / log_t.exp(), t)
        loss.backward()
        return loss

    opt.step(closure)
    return float(log_t.detach().exp())


def calibrate(model: str) -> float:
    val = load(model, "val")
    temperature = fit_temperature(val.logits, val.label)
    update_meta(model, temperature=temperature)
    return temperature


def calibrated_probs(model: str, split: str) -> tuple[Predictions, np.ndarray]:
    p = load(model, split)
    return p, p.probs(meta(model).get("temperature", 1.0))
