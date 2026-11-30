import type { PlanRequest } from "@/lib/contracts";

export const BAKED_ROOT = "/data/baked/";

export interface BakedManifest {
  generated_at: string;
  timefold_solver: string | null;
  patches: string;
  forecasts: Record<string, { base: string; skip: Record<string, string> }>;
  plans: Record<string, { request: PlanRequest; file: string }>;
}

let manifest: Promise<BakedManifest | null> | null = null;

export function bakedManifest(): Promise<BakedManifest | null> {
  manifest ??= fetch(`${BAKED_ROOT}manifest.json`)
    .then((response) => (response.ok ? (response.json() as Promise<BakedManifest>) : null))
    .catch(() => null);
  return manifest;
}

export const bakedUrl = (path: string) => new URL(path, new URL(BAKED_ROOT, window.location.origin));
