import type { DataSource } from "@/lib/api/status";
import type { PatchFeature } from "@/lib/contracts";
import { browserSimulationSupported, simulateSkip } from "@/lib/sim/client";
import type { ProbabilityFrames } from "./raster";
import { loadSkipFrames, type LoadedForecast } from "./source";

export type SkipSource = "browser" | DataSource;

export interface SkipImpact {
  patchId: string;
  propertyId: string;
  frames: ProbabilityFrames;
  added_m2: number[];
  source: SkipSource;
  nSims: number;
  elapsedMs: number | null;
}

export async function skipImpact(patch: PatchFeature, patches: PatchFeature[], base: LoadedForecast): Promise<SkipImpact> {
  const { id: patchId, property_id: propertyId } = patch.properties;
  if (browserSimulationSupported()) {
    try {
      const removal = base.meta.per_patch_removal_method?.[patchId];
      const simulated = new Set(base.meta.patches.map((p) => p.id));
      const neighbours = patches.filter((p) => simulated.has(p.properties.id));
      const run = await simulateSkip(propertyId, base.meta.habitat_source, patch, removal, neighbours);
      return { patchId, propertyId, frames: run.frames, added_m2: run.added_m2, source: "browser", nSims: run.nSims, elapsedMs: run.elapsedMs };
    } catch (error) {
      console.warn("In-browser simulation failed; using the API's forecasts instead.", error);
    }
  }
  const added_m2 = base.meta.per_patch_prevented_m2[patchId];
  if (!added_m2) throw new Error(`The forecast has no value for ${patchId}`);
  const skip = await loadSkipFrames(propertyId, patchId, base);
  return { patchId, propertyId, frames: skip.frames, added_m2, source: skip.source, nSims: skip.nSims, elapsedMs: null };
}
