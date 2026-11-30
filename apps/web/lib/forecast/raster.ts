import { readPixels } from "@/lib/canvas";
import type { ForecastLayer, LocalForecastResponse, RemovalMethod } from "@/lib/contracts";
import type { LngLat } from "@/lib/geo/polygon";

export type BakedForecastLayer = Omit<ForecastLayer, "p_invaded_png_b64"> & { p_invaded_png: string };
export type BakedForecast = Omit<LocalForecastResponse, "layers"> & { layers: BakedForecastLayer[] };

export interface BakedSkip {
  patch_id: string;
  removal_method: RemovalMethod | null;
  n_sims: number;
  layers: { year: number; added_png: string }[];
}

export interface ProbabilityFrames {
  width: number;
  height: number;
  corners: [LngLat, LngLat, LngLat, LngLat];
  horizons: number[];
  frames: Uint8Array[];
}

export interface ForecastRaster extends ProbabilityFrames {
  expected_m2: number[];
  ci90_m2: [number, number][];
}

async function decodeGray(png: Blob, width: number, height: number) {
  const bitmap = await createImageBitmap(png, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const rgba = readPixels(bitmap, width, height);
  const values = new Uint8Array(width * height);
  for (let i = 0; i < values.length; i++) values[i] = rgba[i * 4];
  return values;
}

async function layerPng(layer: ForecastLayer | BakedForecastLayer, baseUrl: string | URL, signal?: AbortSignal) {
  if ("p_invaded_png_b64" in layer) {
    return new Blob([Uint8Array.from(atob(layer.p_invaded_png_b64), (c) => c.charCodeAt(0))], { type: "image/png" });
  }
  const response = await fetch(new URL(layer.p_invaded_png, baseUrl), { signal });
  if (!response.ok) throw new Error(`${layer.p_invaded_png}: HTTP ${response.status}`);
  return response.blob();
}

export async function decodeForecast(
  forecast: LocalForecastResponse | BakedForecast,
  baseUrl: string | URL,
  signal?: AbortSignal,
): Promise<ForecastRaster> {
  const { width, height } = forecast.grid;
  const layers: (ForecastLayer | BakedForecastLayer)[] = forecast.layers.toSorted((a, b) => a.year - b.year);
  return {
    width,
    height,
    corners: forecast.corners,
    horizons: layers.map((l) => l.year),
    frames: await Promise.all(layers.map(async (l) => decodeGray(await layerPng(l, baseUrl, signal), width, height))),
    expected_m2: layers.map((l) => l.expected_invaded_m2),
    ci90_m2: layers.map((l) => l.ci90_m2),
  };
}

export async function decodeSkip(skip: BakedSkip, base: ProbabilityFrames, baseUrl: URL, signal?: AbortSignal): Promise<ProbabilityFrames> {
  const layers = skip.layers.toSorted((a, b) => a.year - b.year);
  const frames = await Promise.all(
    layers.map(async (layer) => {
      const response = await fetch(new URL(layer.added_png, baseUrl), { signal });
      if (!response.ok) throw new Error(`${layer.added_png}: HTTP ${response.status}`);
      return decodeGray(await response.blob(), base.width, base.height);
    }),
  );
  return { width: base.width, height: base.height, corners: base.corners, horizons: layers.map((l) => l.year), frames };
}

function bracket(horizons: number[], yearsAhead: number) {
  let lower = -1;
  for (let i = 0; i < horizons.length; i++) if (horizons[i] <= yearsAhead) lower = i;
  const upper = Math.min(lower + 1, horizons.length - 1);
  const t0 = lower < 0 ? 0 : horizons[lower];
  const t1 = horizons[upper];
  return { lower, upper, weight: t1 === t0 ? 1 : (yearsAhead - t0) / (t1 - t0) };
}

export function seriesAt(horizons: number[], values: number[], yearsAhead: number) {
  const { lower, upper, weight } = bracket(horizons, yearsAhead);
  const from = lower < 0 ? 0 : values[lower];
  return from + (values[upper] - from) * weight;
}

export function expectedAt(raster: ForecastRaster, yearsAhead: number) {
  const at = (values: number[]) => seriesAt(raster.horizons, values, yearsAhead);
  return {
    expected_m2: at(raster.expected_m2),
    ci90_m2: [at(raster.ci90_m2.map((c) => c[0])), at(raster.ci90_m2.map((c) => c[1]))] as [number, number],
  };
}

export function addedProbability(withPatch: ProbabilityFrames, withoutPatch: ProbabilityFrames): ProbabilityFrames {
  const { width, height, corners, horizons } = withPatch;
  return {
    width,
    height,
    corners,
    horizons,
    frames: withPatch.frames.map((frame, k) => {
      const out = new Uint8Array(frame.length);
      const other = withoutPatch.frames[k];
      for (let i = 0; i < frame.length; i++) out[i] = Math.max(0, frame[i] - other[i]);
      return out;
    }),
  };
}

const RAMP_STOPS: [p: number, rgba: [number, number, number, number]][] = [
  [0.02, [224, 176, 0, 0]],
  [0.08, [224, 176, 0, 120]],
  [0.3, [232, 118, 43, 180]],
  [0.6, [215, 38, 61, 215]],
  [1, [255, 92, 110, 240]],
];

const FORECAST_RAMP = (() => {
  const lut = new Uint8ClampedArray(256 * 4);
  for (let i = 0; i < 256; i++) {
    const p = i / 255;
    const k = RAMP_STOPS.findIndex(([stop]) => stop >= p);
    if (k <= 0) continue;
    const [p0, c0] = RAMP_STOPS[k - 1];
    const [p1, c1] = RAMP_STOPS[k];
    const w = (p - p0) / (p1 - p0);
    for (let c = 0; c < 4; c++) lut[i * 4 + c] = c0[c] + (c1[c] - c0[c]) * w;
  }
  return lut;
})();

export function paintForecast(raster: ProbabilityFrames, yearsAhead: number, image: ImageData) {
  const { lower, upper, weight } = bracket(raster.horizons, yearsAhead);
  const a = lower < 0 ? null : raster.frames[lower];
  const b = raster.frames[upper];
  const out = image.data;
  for (let i = 0; i < b.length; i++) {
    const p = Math.round((a ? a[i] : 0) * (1 - weight) + b[i] * weight);
    out.set(FORECAST_RAMP.subarray(p * 4, p * 4 + 4), i * 4);
  }
}
