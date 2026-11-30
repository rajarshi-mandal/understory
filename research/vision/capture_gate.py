from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image
from scipy.sparse import csr_matrix

import conformal
import predictions as P
from common import HARM_GROUPS, REPO, VISION, ClassRegistry, log, setup_logging, write_json
from datasets import load_index

MODEL = "student_bioclip_coreml_mlp4"
ALPHA = 0.01
SHARPNESS_QUANTILE = 0.01
SHARPNESS_SIZE = 256
GATE_RESULTS = VISION / "results" / "capture_gate.json"


def _keys(x: np.ndarray, a: float = -0.5) -> np.ndarray:
    x = np.abs(x)
    return np.where(x < 1, ((a + 2) * x - (a + 3)) * x * x + 1,
                    np.where(x < 2, ((a * x - 5 * a) * x + 8 * a) * x - 4 * a, 0.0))


def _resample_matrix(n_in: int, n_out: int) -> csr_matrix:
    f = n_in / n_out
    fs = max(f, 1.0)
    support = 2.0 * fs
    rows, cols, vals = [], [], []
    for i in range(n_out):
        c = (i + 0.5) * f
        lo, hi = max(int(c - support + 0.5), 0), min(int(c + support + 0.5), n_in)
        j = np.arange(lo, hi)
        w = _keys((j - c + 0.5) / fs)
        w = w / w.sum()
        rows += [i] * len(j)
        cols += j.tolist()
        vals += w.tolist()
    return csr_matrix((vals, (rows, cols)), shape=(n_out, n_in))


def luma(img: Image.Image) -> np.ndarray:
    rgb = np.asarray(img.convert("RGB"), dtype=np.float64)
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0


def resize_crop_luma(y: np.ndarray, size: int = SHARPNESS_SIZE) -> np.ndarray:
    h, w = y.shape
    if min(w, h) != size:
        nw, nh = (size, round(h * size / w)) if w <= h else (round(w * size / h), size)
        y = _resample_matrix(h, nh) @ (_resample_matrix(w, nw) @ y.T).T
    h, w = y.shape
    left, top = (w - size) // 2, (h - size) // 2
    return y[top:top + size, left:left + size]


def laplacian_variance(y: np.ndarray) -> float:
    p = np.pad(y, 1, mode="edge")
    lap = p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] - 4.0 * y
    return float(lap.var())


def sharpness(img: Image.Image) -> float:
    return laplacian_variance(resize_crop_luma(luma(img)))


def _sharpness_of_file(path: str) -> float:
    with Image.open(path) as im:
        return sharpness(im)


def ma_sharpness(frame) -> np.ndarray:
    paths = [str(REPO / p) for p in frame["path"]]
    with ProcessPoolExecutor(max_workers=10) as ex:
        return np.array(list(ex.map(_sharpness_of_file, paths, chunksize=64)))


def run() -> dict:
    registry = ClassRegistry.load()
    test = load_index(["test"]).reset_index(drop=True)
    sharp = ma_sharpness(test)
    groups = np.array(registry.groups)[test["label"].to_numpy()]
    threshold = float(np.quantile(sharp[np.isin(groups, HARM_GROUPS)], SHARPNESS_QUANTILE))
    passes = ~(sharp < threshold)

    preds, probs, frame = conformal.load_split(MODEL, "test")
    order = {p: k for k, p in enumerate(test["photo_id"].to_numpy())}
    ok = passes[[order[p] for p in preds.photo_id]]
    cal_preds, cal_probs = P.calibrated_probs(MODEL, "cal")
    sets = conformal.lac_sets(probs, conformal.shipped_set_thresholds(cal_probs, cal_preds.label, ALPHA))
    s = conformal.target_mass(probs, registry.target_mask)
    gated = conformal.ma_block_calibration(s, preds.label, frame, registry, ALPHA, mode="pac", probs=probs,
                                           sets=sets, gate_ok=ok)
    out = {"min_sharpness": threshold, "sharpness_quantile": SHARPNESS_QUANTILE,
           "ma_pull_test": {MODEL: {"gate": gated}}}
    write_json(GATE_RESULTS, out)
    log.info("min_sharpness %.6f; share of MA photos gated %.4f", threshold, float((~passes).mean()))
    return out


def main() -> None:
    argparse.ArgumentParser().parse_args()
    setup_logging()
    run()


if __name__ == "__main__":
    main()
