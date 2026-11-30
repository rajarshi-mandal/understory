import { readPixels } from "@/lib/canvas";
import type { LngLat } from "@/lib/geo/polygon";
import { TERRAIN_EXAGGERATION, TERRAIN_MAXZOOM, TERRAIN_TILES } from "./basemap";

const DEM_ZOOM = TERRAIN_MAXZOOM;
const SIZE = 256;
const tiles = new Map<string, Promise<Float32Array>>();

function tileUrl(x: number, y: number) {
  return TERRAIN_TILES.replace("{z}", String(DEM_ZOOM)).replace("{x}", String(x)).replace("{y}", String(y));
}

async function loadTile(x: number, y: number): Promise<Float32Array> {
  const response = await fetch(tileUrl(x, y));
  if (!response.ok) throw new Error(`terrain tile ${x}/${y}: HTTP ${response.status}`);
  const bitmap = await createImageBitmap(await response.blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const rgba = readPixels(bitmap, SIZE, SIZE);
  const heights = new Float32Array(SIZE * SIZE);
  for (let i = 0; i < heights.length; i++) heights[i] = rgba[i * 4] * 256 + rgba[i * 4 + 1] + rgba[i * 4 + 2] / 256 - 32768;
  return heights;
}

function tile(x: number, y: number) {
  const key = `${x}/${y}`;
  let promise = tiles.get(key);
  if (!promise) {
    promise = loadTile(x, y);
    promise.catch(() => tiles.delete(key));
    tiles.set(key, promise);
  }
  return promise;
}

function tileCoords([lng, lat]: LngLat): [number, number] {
  const n = 2 ** DEM_ZOOM;
  const phi = (lat * Math.PI) / 180;
  return [((lng + 180) / 360) * n, ((1 - Math.log(Math.tan(phi) + 1 / Math.cos(phi)) / Math.PI) / 2) * n];
}

export async function terrainHeights(points: LngLat[]): Promise<number[]> {
  return Promise.all(
    points.map(async (point) => {
      const [tx, ty] = tileCoords(point);
      const x = Math.floor(tx), y = Math.floor(ty);
      const heights = await tile(x, y);
      const px = Math.min(SIZE - 1.001, Math.max(0, (tx - x) * SIZE - 0.5));
      const py = Math.min(SIZE - 1.001, Math.max(0, (ty - y) * SIZE - 0.5));
      const i = Math.floor(px), j = Math.floor(py);
      const fx = px - i, fy = py - j;
      const at = (dx: number, dy: number) => heights[(j + dy) * SIZE + i + dx];
      const h = at(0, 0) * (1 - fx) * (1 - fy) + at(1, 0) * fx * (1 - fy) + at(0, 1) * (1 - fx) * fy + at(1, 1) * fx * fy;
      return h * TERRAIN_EXAGGERATION;
    }),
  );
}
