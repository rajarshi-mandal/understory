from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image

RISK_RAMP: tuple[tuple[float, tuple[int, int, int, int]], ...] = (
    (0.02, (224, 176, 0, 0)),
    (0.08, (224, 176, 0, 120)),
    (0.30, (232, 118, 43, 180)),
    (0.60, (215, 38, 61, 215)),
    (1.00, (255, 92, 110, 240)),
)


def _ramp_lut() -> np.ndarray:
    lut = np.zeros((256, 4), dtype=np.uint8)
    stops = [s for s, _ in RISK_RAMP]
    for i in range(256):
        p = i / 255
        k = next((j for j, stop in enumerate(stops) if stop >= p), len(stops) - 1)
        if k == 0:
            continue
        (p0, c0), (p1, c1) = RISK_RAMP[k - 1], RISK_RAMP[k]
        w = (p - p0) / (p1 - p0)
        lut[i] = np.round(np.array(c0) + (np.array(c1) - np.array(c0)) * w)
    return lut


RISK_LUT = _ramp_lut()


def quantize(p: np.ndarray) -> np.ndarray:
    return np.rint(np.clip(np.nan_to_num(p, nan=0.0), 0.0, 1.0) * 255.0).astype(np.uint8)


def _png(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=6)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def probability_png_b64(p: np.ndarray) -> str:
    return _png(Image.fromarray(quantize(p)))


def risk_rgba_png_b64(p: np.ndarray) -> str:
    return _png(Image.fromarray(RISK_LUT[quantize(p)]))


def decode_png_b64(data: str) -> np.ndarray:
    with Image.open(io.BytesIO(base64.b64decode(data))) as image:
        return np.asarray(image)
