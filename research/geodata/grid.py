from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from rasterio.transform import Affine


@dataclass(frozen=True)
class Grid:
    x0: float
    y0: float
    cell: float
    width: int
    height: int

    @classmethod
    def covering(cls, bounds: tuple[float, float, float, float], cell: float) -> "Grid":
        minx, miny, maxx, maxy = bounds
        x0, y0 = math.floor(minx / cell) * cell, math.ceil(maxy / cell) * cell
        x1, y1 = math.ceil(maxx / cell) * cell, math.floor(miny / cell) * cell
        return cls(x0, y0, cell, int(round((x1 - x0) / cell)), int(round((y0 - y1) / cell)))

    def padded(self, cells: int) -> "Grid":
        return Grid(self.x0 - cells * self.cell, self.y0 + cells * self.cell, self.cell,
                    self.width + 2 * cells, self.height + 2 * cells)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0 - self.height * self.cell, self.x0 + self.width * self.cell, self.y0)

    @property
    def shape(self) -> tuple[int, int]:
        return (self.height, self.width)

    @property
    def transform(self) -> Affine:
        return Affine(self.cell, 0, self.x0, 0, -self.cell, self.y0)

    def index(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        col = np.floor((x - self.x0) / self.cell).astype(np.int64)
        row = np.floor((self.y0 - y) / self.cell).astype(np.int64)
        inside = (col >= 0) & (col < self.width) & (row >= 0) & (row < self.height)
        return np.where(inside, row * self.width + col, -1)

    def centers(self) -> tuple[np.ndarray, np.ndarray]:
        xs = self.x0 + (np.arange(self.width) + 0.5) * self.cell
        ys = self.y0 - (np.arange(self.height) + 0.5) * self.cell
        return np.meshgrid(xs, ys)

    def crop(self, array: np.ndarray, inner: "Grid") -> np.ndarray:
        c0 = int(round((inner.x0 - self.x0) / self.cell))
        r0 = int(round((self.y0 - inner.y0) / self.cell))
        return array[r0:r0 + inner.height, c0:c0 + inner.width]

    def sidecar(self) -> dict:
        return {"crs": "EPSG:26986", "origin": [self.x0, self.y0], "origin_corner": "upper_left",
                "row_order": "north_to_south", "cell_m": self.cell, "width": self.width,
                "height": self.height, "bounds": list(self.bounds)}
