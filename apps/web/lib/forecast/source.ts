import { withDemoSession } from "@/lib/api/demo-session";
import { apiStatus, type DataSource } from "@/lib/api/status";
import type { LocalForecastResponse } from "@/lib/contracts";
import { bakedManifest, bakedUrl } from "@/lib/data/baked";
import {
  addedProbability,
  decodeForecast,
  decodeSkip,
  type BakedForecast,
  type BakedSkip,
  type ForecastRaster,
  type ProbabilityFrames,
} from "./raster";

export interface LoadedForecast {
  raster: ForecastRaster;
  meta: Omit<LocalForecastResponse, "layers">;
  source: DataSource;
}

function withoutLayers(forecast: LocalForecastResponse | BakedForecast): LoadedForecast["meta"] {
  const meta: LoadedForecast["meta"] & { layers?: unknown } = { ...forecast };
  delete meta.layers;
  return meta;
}

async function liveForecast(propertyId: string, removed: string[], signal?: AbortSignal): Promise<LoadedForecast | null> {
  if (!(await apiStatus()).api) return null;
  const response = await fetch("/api/forecast", {
    method: "POST",
    headers: withDemoSession({ "Content-Type": "application/json" }),
    body: JSON.stringify({ property_id: propertyId, removed_patch_ids: removed }),
    signal,
  });
  if (!response.ok) return null;
  const forecast = (await response.json()) as LocalForecastResponse;
  return { raster: await decodeForecast(forecast, window.location.href, signal), meta: withoutLayers(forecast), source: "live" };
}

async function bakedJson<T>(path: string | undefined, what: string, signal?: AbortSignal): Promise<{ data: T; url: URL }> {
  if (!path) throw new Error(`Nothing precomputed for ${what}`);
  const url = bakedUrl(path);
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return { data: (await response.json()) as T, url };
}

export async function loadForecast(propertyId: string, signal?: AbortSignal): Promise<LoadedForecast> {
  const live = await liveForecast(propertyId, [], signal);
  if (live) return live;
  const path = (await bakedManifest())?.forecasts[propertyId]?.base;
  const { data, url } = await bakedJson<BakedForecast>(path, propertyId, signal);
  return { raster: await decodeForecast(data, url, signal), meta: withoutLayers(data), source: "baked" };
}

export async function loadSkipFrames(
  propertyId: string,
  patchId: string,
  base: LoadedForecast,
): Promise<{ frames: ProbabilityFrames; source: DataSource; nSims: number }> {
  if (base.source === "live") {
    const cleared = await liveForecast(propertyId, [patchId]);
    if (cleared) return { frames: addedProbability(base.raster, cleared.raster), source: "live", nSims: cleared.meta.n_sims };
  }
  const path = (await bakedManifest())?.forecasts[propertyId]?.skip[patchId];
  const { data, url } = await bakedJson<BakedSkip>(path, `skipping ${patchId}`);
  return { frames: await decodeSkip(data, base.raster, url), source: "baked", nSims: data.n_sims };
}

export async function forecastPropertyIds(): Promise<string[]> {
  return Object.keys((await bakedManifest())?.forecasts ?? {});
}
