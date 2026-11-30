import type { Map as MapLibreMap } from "maplibre-gl";
import { type SpeciesShape } from "@/lib/species";

const SIZE = 48;
export const MARKER_RADIUS = 12;

const SHAPES: SpeciesShape[] = ["circle", "triangle", "diamond", "square", "hexagon"];

export const markerImage = (shape: SpeciesShape) => `species-marker-${shape}`;

function box(px: number, py: number, half: number) {
  const qx = Math.abs(px) - half;
  const qy = Math.abs(py) - half;
  return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0);
}

function signedDistance(shape: SpeciesShape, x: number, y: number, r: number): number {
  switch (shape) {
    case "circle":
      return Math.hypot(x, y) - r;
    case "square":
      return box(x, y, r * 0.88);
    case "diamond":
      return box((x + y) / Math.SQRT2, (y - x) / Math.SQRT2, (r * 1.16) / Math.SQRT2);
    case "triangle": {
      const k = Math.sqrt(3);
      const half = r * 1.08;
      let px = Math.abs(x) - half;
      let py = -(y - r * 0.12) + half / k;
      if (px + k * py > 0) [px, py] = [(px - k * py) / 2, (-k * px - py) / 2];
      px -= Math.min(Math.max(px, -2 * half), 0);
      return -Math.hypot(px, py) * Math.sign(py);
    }
    case "hexagon": {
      const [kx, ky, kz] = [-0.866025404, 0.5, 0.577350269];
      const apothem = r * 0.93;
      let px = Math.abs(x);
      let py = Math.abs(y);
      const d = 2 * Math.min(kx * px + ky * py, 0);
      px -= d * kx;
      py -= d * ky;
      px -= Math.min(Math.max(px, -kz * apothem), kz * apothem);
      py -= apothem;
      return Math.hypot(px, py) * Math.sign(py);
    }
  }
}

function sdfImage(shape: SpeciesShape) {
  const data = new Uint8ClampedArray(SIZE * SIZE * 4);
  const c = SIZE / 2;
  for (let j = 0; j < SIZE; j++) {
    for (let i = 0; i < SIZE; i++) {
      const d = signedDistance(shape, i + 0.5 - c, j + 0.5 - c, MARKER_RADIUS);
      const o = (j * SIZE + i) * 4;
      data[o] = data[o + 1] = data[o + 2] = 255;
      data[o + 3] = Math.round(Math.min(1, Math.max(0, (6 - d) / 8)) * 255);
    }
  }
  return { width: SIZE, height: SIZE, data };
}

export function addMarkerImages(map: MapLibreMap) {
  for (const shape of SHAPES) {
    if (!map.hasImage(markerImage(shape))) map.addImage(markerImage(shape), sdfImage(shape), { sdf: true });
  }
}
