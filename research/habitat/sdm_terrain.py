from __future__ import annotations

import heapq
from collections import deque

import numpy as np
from scipy import ndimage

FACTOR = 5
EPS = 1e-5
MFD_EXPONENT = 1.1
MIN_TAN_BETA = 1e-3

_OFFSETS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def block_mean(a: np.ndarray, f: int) -> np.ndarray:
    import warnings
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    b = a[:h, :w].reshape(h // f, f, w // f, f)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(b, axis=(1, 3)) if np.isnan(b).any() else b.mean(axis=(1, 3))


def priority_flood_eps(dem: np.ndarray, valid: np.ndarray) -> np.ndarray:
    h, w = dem.shape
    z = np.where(valid, dem, np.nan).astype(np.float64).ravel().tolist()
    closed = (~valid).ravel().tolist()
    edge = valid & ~ndimage.binary_erosion(valid, structure=np.ones((3, 3), bool), border_value=0)
    open_q = [(z[i], i) for i in np.flatnonzero(edge.ravel())]
    heapq.heapify(open_q)
    for _, i in open_q:
        closed[i] = True
    pit = deque()
    while open_q or pit:
        if pit:
            c = pit.popleft()
        else:
            _, c = heapq.heappop(open_q)
        r, col = divmod(c, w)
        zc = z[c]
        for dr, dc in _OFFSETS:
            rr, cc = r + dr, col + dc
            if 0 <= rr < h and 0 <= cc < w:
                n = rr * w + cc
                if closed[n]:
                    continue
                closed[n] = True
                if z[n] <= zc + EPS:
                    z[n] = zc + EPS
                    pit.append(n)
                else:
                    heapq.heappush(open_q, (z[n], n))
    return np.array(z).reshape(h, w)


def mfd_accumulation(filled: np.ndarray, valid: np.ndarray, cell: float) -> np.ndarray:
    h, w = filled.shape
    zp = np.pad(np.where(valid, filled, np.inf), 1, constant_values=np.inf)
    weights = np.zeros((8, h, w))
    for k, (dr, dc) in enumerate(_OFFSETS):
        nb = zp[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]
        drop = (filled - nb) / (cell * np.hypot(dr, dc))
        weights[k] = np.where(valid & np.isfinite(nb) & (drop > 0), np.maximum(drop, 0) ** MFD_EXPONENT, 0)
    total = weights.sum(axis=0)
    weights = np.divide(weights, total, out=np.zeros_like(weights), where=total > 0)
    order = np.argsort(np.where(valid, -filled, np.inf), axis=None, kind="stable")
    order = order[valid.ravel()[order]]
    acc = valid.astype(np.float64).ravel().tolist()
    wk = [weights[k].ravel().tolist() for k in range(8)]
    step = [dr * w + dc for dr, dc in _OFFSETS]
    for c in order.tolist():
        a = acc[c]
        for k in range(8):
            wt = wk[k][c]
            if wt:
                acc[c + step[k]] += a * wt
    return np.array(acc).reshape(h, w)


def slope_twi(dtm2: np.ndarray, valid2: np.ndarray, cell2: float) -> tuple[np.ndarray, np.ndarray]:
    cell = cell2 * FACTOR
    dem = block_mean(np.where(valid2, dtm2, np.nan), FACTOR)
    valid = np.isfinite(dem)
    if (~valid).any():
        _, (ri, ci) = ndimage.distance_transform_edt(~valid, return_indices=True)
        dem_f = dem[ri, ci]
    else:
        dem_f = dem
    gy, gx = np.gradient(dem_f, cell)
    tan_beta = np.hypot(gx, gy)
    filled = priority_flood_eps(dem_f, valid)
    acc = mfd_accumulation(filled, valid, cell)
    sca = acc * cell * cell / cell
    with np.errstate(divide="ignore"):
        twi = np.log(sca / np.maximum(tan_beta, MIN_TAN_BETA))
    slope = np.degrees(np.arctan(tan_beta))
    out = []
    for a in (slope, twi):
        a = np.where(valid, a, np.nan)
        _, (ri, ci) = ndimage.distance_transform_edt(~valid, return_indices=True)
        a = a[ri, ci]
        rows = (np.arange(dtm2.shape[0]) + 0.5) / FACTOR - 0.5
        cols = (np.arange(dtm2.shape[1]) + 0.5) / FACTOR - 0.5
        rr, cc = np.meshgrid(rows, cols, indexing="ij")
        up = ndimage.map_coordinates(a, [rr.ravel(), cc.ravel()], order=1, mode="nearest").reshape(dtm2.shape)
        up[~valid2] = np.nan
        out.append(up.astype(np.float32))
    return out[0], out[1]
