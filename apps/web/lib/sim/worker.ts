import type { RemovalMethod } from "@/lib/contracts";
import type { LngLat } from "@/lib/geo/polygon";
import type { SimJob, SimReply } from "./protocol";

interface Grid {
  origin: [number, number];
  cell_m: number;
  width: number;
  height: number;
}

interface UnderstorySim {
  patchesFromGeoJson(request: { geojson: string; grid: Grid; property_id?: string }): { id: string; species: string }[];
  runLocalForecast(request: {
    grid: Grid;
    habitat: Record<string, Float32Array>;
    water: Float32Array | null;
    patches: { id: string; species: string }[];
    horizon_years: number;
    n_sims: number;
    seed: number;
    removed_patch_ids: string[];
    removal_methods: Record<string, RemovalMethod>;
    attribution: boolean;
  }): { layers: { year: number; p_invaded: Float32Array; expected_invaded_m2: number }[] };
  epsg26986ToLonLat(x: number, y: number): [number, number];
}

type Source = "sdm" | "rules";

interface PackedHabitat {
  grid: Grid;
  scale: number;
  habitat: Partial<Record<Source, Record<string, string>>>;
  best: Record<string, Source> | null;
  water: string | null;
}

interface Landscape extends PackedHabitat {
  corners: [LngLat, LngLat, LngLat, LngLat];
  waterValues: Float32Array | null;
  bands: Map<string, Promise<Float32Array>>;
  url: URL;
}

const MODULE_URL = "/sim/understory_sim.mjs";

let simulator: Promise<UnderstorySim> | undefined;
const landscapes = new Map<string, Promise<Landscape>>();

function loadSimulator() {
  const url = new URL(MODULE_URL, self.location.origin).href;
  simulator ??= import(/* webpackIgnore: true */ /* turbopackIgnore: true */ url)
    .then((module: { default: () => Promise<UnderstorySim> }) => module.default())
    .catch((error: unknown) => {
      simulator = undefined;
      throw error;
    });
  return simulator;
}

async function fetchBand(url: URL, scale: number) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url.pathname}: HTTP ${response.status}`);
  let bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const inflated = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    bytes = new Uint8Array(await new Response(inflated).arrayBuffer());
  }
  const values = new Float32Array(bytes.length);
  for (let i = 0; i < bytes.length; i++) values[i] = bytes[i] / scale;
  return values;
}

async function loadLandscape(propertyId: string, sim: UnderstorySim): Promise<Landscape> {
  const url = new URL(`/data/sim/${propertyId}/habitat.json`, self.location.origin);
  const response = await fetch(url);
  if (!response.ok) throw new Error(`No habitat grid for ${propertyId}`);
  const packed = (await response.json()) as PackedHabitat;
  const { origin: [x0, y0], cell_m, width, height } = packed.grid;
  const x1 = x0 + width * cell_m;
  const y1 = y0 - height * cell_m;
  return {
    ...packed,
    corners: [sim.epsg26986ToLonLat(x0, y0), sim.epsg26986ToLonLat(x1, y0), sim.epsg26986ToLonLat(x1, y1), sim.epsg26986ToLonLat(x0, y1)],
    waterValues: packed.water ? await fetchBand(new URL(packed.water, url), packed.scale) : null,
    bands: new Map(),
    url,
  };
}

function speciesHabitat(landscape: Landscape, habitatSource: string, species: string) {
  const source = habitatSource === "best" ? landscape.best?.[species] : (habitatSource as Source);
  const file = source ? landscape.habitat[source]?.[species] : undefined;
  if (!file) return Promise.reject(new Error(`No ${habitatSource} habitat for ${species}`));
  let band = landscape.bands.get(file);
  if (!band) {
    band = fetchBand(new URL(file, landscape.url), landscape.scale);
    landscape.bands.set(file, band);
  }
  return band;
}

async function run(job: SimJob): Promise<SimReply> {
  const sim = await loadSimulator();
  let landscape = landscapes.get(job.propertyId);
  if (!landscape) {
    landscape = loadLandscape(job.propertyId, sim);
    landscapes.set(job.propertyId, landscape);
  }
  const loaded = await landscape;
  const { grid, corners, waterValues } = loaded;
  const bands = await Promise.all(job.species.map((species) => speciesHabitat(loaded, job.habitatSource, species)));
  const habitat = Object.fromEntries(job.species.map((species, i) => [species, bands[i]]));
  const patches = sim.patchesFromGeoJson({ geojson: job.patches, grid, property_id: job.propertyId });

  const started = performance.now();
  const result = sim.runLocalForecast({
    grid,
    habitat,
    water: waterValues,
    patches,
    horizon_years: job.horizonYears,
    n_sims: job.nSims,
    seed: job.seed,
    removed_patch_ids: job.removed,
    removal_methods: job.removalMethods,
    attribution: false,
  });
  const elapsedMs = performance.now() - started;

  const frames = result.layers.map(({ p_invaded }) => {
    const frame = new Uint8Array(p_invaded.length);
    for (let i = 0; i < frame.length; i++) frame[i] = Math.round(p_invaded[i] * 255);
    return frame;
  });
  return {
    ok: true,
    id: job.id,
    width: grid.width,
    height: grid.height,
    corners,
    horizons: result.layers.map((l) => l.year),
    frames,
    expected_m2: result.layers.map((l) => l.expected_invaded_m2),
    elapsedMs,
  };
}

self.onmessage = async ({ data: job }: MessageEvent<SimJob>) => {
  try {
    const reply = await run(job);
    self.postMessage(reply, { transfer: reply.ok ? reply.frames.map((f) => f.buffer) : [] });
  } catch (error) {
    landscapes.delete(job.propertyId);
    self.postMessage({ ok: false, id: job.id, error: (error as Error).message ?? String(error) } satisfies SimReply);
  }
};
