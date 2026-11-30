import type { PatchFeature, RemovalMethod } from "@/lib/contracts";
import { addedProbability, type ProbabilityFrames } from "@/lib/forecast/raster";
import { FORECAST_SEED, FORECAST_YEARS } from "@/lib/forecast/settings";
import type { SimJob, SimOutput, SimReply } from "./protocol";

export const BROWSER_SIMULATIONS = 16;
const TIMEOUT_MS = 60_000;

export interface SkipSimulation {
  frames: ProbabilityFrames;
  added_m2: number[];
  nSims: number;
  elapsedMs: number;
}

class SimWorker {
  private readonly worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module", name: "understory-sim" });
  private readonly pending = new Map<number, { resolve: (output: SimOutput) => void; reject: (error: Error) => void }>();
  private nextId = 0;

  constructor() {
    this.worker.onmessage = ({ data }: MessageEvent<SimReply>) => {
      const job = this.pending.get(data.id);
      this.pending.delete(data.id);
      if (data.ok) job?.resolve(data);
      else job?.reject(new Error(data.error));
    };
    this.worker.onerror = (event) => {
      for (const job of this.pending.values()) job.reject(new Error(event.message || "Simulator worker failed"));
      this.pending.clear();
    };
  }

  run(job: Omit<SimJob, "id">): Promise<SimOutput> {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ ...job, id } satisfies SimJob);
    });
  }
}

let pool: [SimWorker, SimWorker] | null = null;
const results = new Map<string, Promise<SkipSimulation>>();

export const browserSimulationSupported = () =>
  typeof WebAssembly === "object" && typeof Worker === "function" && typeof DecompressionStream === "function";

async function simulate(
  propertyId: string,
  habitatSource: string,
  patch: PatchFeature,
  removal: RemovalMethod | undefined,
  patches: PatchFeature[],
): Promise<SkipSimulation> {
  pool ??= [new SimWorker(), new SimWorker()];
  const job = {
    propertyId,
    species: [...new Set(patches.map((p) => p.properties.species))],
    habitatSource,
    removalMethods: removal ? { [patch.properties.id]: removal } : {},
    patches: JSON.stringify({ type: "FeatureCollection", features: patches }),
    nSims: BROWSER_SIMULATIONS,
    seed: FORECAST_SEED,
    horizonYears: FORECAST_YEARS.at(-1)!,
  };
  const started = performance.now();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error("The simulation timed out")), TIMEOUT_MS);
  });
  const [skipped, cleared] = await Promise.race([
    Promise.all([pool[0].run({ ...job, removed: [] }), pool[1].run({ ...job, removed: [patch.properties.id] })]),
    timeout,
  ]).finally(() => clearTimeout(timer));
  return {
    frames: addedProbability(skipped, cleared),
    added_m2: skipped.expected_m2.map((m2, i) => m2 - cleared.expected_m2[i]),
    nSims: BROWSER_SIMULATIONS,
    elapsedMs: performance.now() - started,
  };
}

export function simulateSkip(
  propertyId: string,
  habitatSource: string,
  patch: PatchFeature,
  removal: RemovalMethod | undefined,
  patches: PatchFeature[],
): Promise<SkipSimulation> {
  const key = `${propertyId}/${habitatSource}/${patch.properties.id}/${removal ?? "cut"}`;
  let result = results.get(key);
  if (!result) {
    result = simulate(propertyId, habitatSource, patch, removal, patches);
    result.catch(() => results.delete(key));
    results.set(key, result);
  }
  return result;
}
