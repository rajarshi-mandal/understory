from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ..settings import REPO_ROOT

GATE_RESULTS = REPO_ROOT / "data" / "vision" / "capture_gate.json"
SHARPNESS_SIZE = 256
DEFAULT_RETAKE_HINT = ("Retake closer so the plant fills the frame: hold the phone steady (brace it in dim light) and "
                       "use 1x or 2x, not digital zoom.")


@dataclass(frozen=True)
class CaptureGate:
    max_digital_zoom: float
    min_sharpness: float
    main_camera_focal35mm: dict[str, float]
    default_iphone_focal35mm: float = 26.0
    version: int = 1
    retake_hint: str = DEFAULT_RETAKE_HINT

    @classmethod
    def from_dict(cls, block: dict[str, Any]) -> CaptureGate:
        return cls(max_digital_zoom=float(block["max_digital_zoom"]), min_sharpness=float(block["min_sharpness"]),
                   main_camera_focal35mm={k: float(v) for k, v in (block.get("main_camera_focal35mm") or {}).items()},
                   default_iphone_focal35mm=float(block.get("default_iphone_focal35mm") or 26.0),
                   version=int(block.get("version") or 1),
                   retake_hint=str(block.get("retake_hint") or DEFAULT_RETAKE_HINT))

    @classmethod
    def load(cls, path: Path = GATE_RESULTS) -> CaptureGate | None:
        try:
            return cls.from_dict(json.loads(path.read_text()))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def zoom(self, make: str | None, model: str | None, focal35: float | None,
             digital_zoom_ratio: float | None) -> tuple[float | None, str]:
        if focal35 and (make or "").strip().lower() == "apple":
            base = self.main_camera_focal35mm.get((model or "").strip(), self.default_iphone_focal35mm)
            return float(focal35) / base, "focal35"
        if digital_zoom_ratio:
            return float(digital_zoom_ratio), "digital_zoom_ratio_lower_bound"
        return None, "unknown"

    def check(self, zoom: float | None, sharpness: float | None) -> str:
        zoomed = zoom is not None and zoom > self.max_digital_zoom
        blurred = sharpness is not None and sharpness < self.min_sharpness
        return "zoom+blur" if zoomed and blurred else "zoom" if zoomed else "blur" if blurred else ""


def _keys(x: np.ndarray, a: float = -0.5) -> np.ndarray:
    x = np.abs(x)
    return np.where(x < 1, ((a + 2) * x - (a + 3)) * x * x + 1,
                    np.where(x < 2, ((a * x - 5 * a) * x + 8 * a) * x - 4 * a, 0.0))


def _resample_matrix(n_in: int, n_out: int) -> np.ndarray:
    f = n_in / n_out
    fs = max(f, 1.0)
    support = 2.0 * fs
    m = np.zeros((n_out, n_in))
    for i in range(n_out):
        c = (i + 0.5) * f
        lo, hi = max(int(c - support + 0.5), 0), min(int(c + support + 0.5), n_in)
        w = _keys((np.arange(lo, hi) - c + 0.5) / fs)
        m[i, lo:hi] = w / w.sum()
    return m


def _luma(rgb: np.ndarray) -> np.ndarray:
    block = rgb.astype(np.float64)
    return (0.299 * block[..., 0] + 0.587 * block[..., 1] + 0.114 * block[..., 2]) / 255.0


def _laplacian_variance(y: np.ndarray) -> float:
    p = np.pad(y, 1, mode="edge")
    lap = p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] - 4.0 * y
    return float(lap.var())


def sharpness_of_crop(crop: Image.Image) -> float:
    return _laplacian_variance(_luma(np.asarray(crop.convert("RGB"))))


def sharpness(upright_rgb: Image.Image, size: int = SHARPNESS_SIZE, rows_per_block: int = 512) -> float:
    rgb = np.asarray(upright_rgb.convert("RGB"))
    h, w = rgb.shape[:2]
    if min(w, h) == size:
        y = _luma(rgb)
    else:
        nw, nh = (size, round(h * size / w)) if w <= h else (round(w * size / h), size)
        across = _resample_matrix(w, nw).T
        rows = np.empty((h, nw))
        for start in range(0, h, rows_per_block):
            rows[start:start + rows_per_block] = _luma(rgb[start:start + rows_per_block]) @ across
        y = _resample_matrix(h, nh) @ rows
    h, w = y.shape
    left, top = (w - size) // 2, (h - size) // 2
    value = _laplacian_variance(y[top:top + size, left:left + size])
    return value if math.isfinite(value) else 0.0
