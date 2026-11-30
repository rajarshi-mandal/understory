import { withDemoSession } from "@/lib/api/demo-session";
import type {
  Collection,
  OccurrenceFeature,
  PatchFeature,
  PatchStatus,
  PropertyFeature,
  TrailFeature,
} from "@/lib/contracts";
import { apiStatus } from "@/lib/api/status";
import { BAKED_ROOT } from "@/lib/data/baked";
import { bboxOf, labelPoint, type BBox, type LngLat } from "@/lib/geo/polygon";
import type { SpeciesKey } from "@/lib/species";

const LEXINGTON_DATA_PATH = "/data/lexington";

export const LEXINGTON_FILES = {
  properties: "properties.geojson",
  patches: "patches_seed.geojson",
  trails: "trails.geojson",
  occurrences: "occurrences.geojson",
} as const;

export interface LexingtonData {
  properties: Collection<PropertyFeature>;
  patches: Collection<PatchFeature>;
  trails: Collection<TrailFeature>;
  occurrences: Collection<OccurrenceFeature>;
}

const emptyCollection = <F extends PropertyFeature | PatchFeature | TrailFeature | OccurrenceFeature>(): Collection<F> => ({
  type: "FeatureCollection",
  features: [],
});

async function fetchCollection(url: string, signal: AbortSignal): Promise<Collection<PatchFeature> | null> {
  try {
    const response = await fetch(url, { signal, cache: "no-store", headers: withDemoSession() });
    return response.ok ? ((await response.json()) as Collection<PatchFeature>) : null;
  } catch {
    return null;
  }
}

async function fetchFieldPatches(signal?: AbortSignal): Promise<Collection<PatchFeature> | null> {
  if ((await apiStatus()).api) {
    const timeout = AbortSignal.timeout(4000);
    const live = await fetchCollection("/api/patches", signal ? AbortSignal.any([signal, timeout]) : timeout);
    if (live) return live;
  }
  return fetchCollection(`${BAKED_ROOT}patches.geojson`, signal ?? AbortSignal.timeout(10_000));
}

function mergePatches(bundled: Collection<PatchFeature>, field: Collection<PatchFeature> | null): Collection<PatchFeature> {
  if (!field) return bundled;
  const byId = new Map(bundled.features.map((f) => [f.properties.id, f]));
  for (const feature of field.features) byId.set(feature.properties.id, feature);
  return { ...bundled, features: [...byId.values()] };
}

export async function fetchLexingtonData(signal?: AbortSignal): Promise<LexingtonData> {
  async function load<F extends PropertyFeature | PatchFeature | TrailFeature | OccurrenceFeature>(file: string, required: boolean) {
    const response = await fetch(`${LEXINGTON_DATA_PATH}/${file}`, { signal });
    if (response.ok) return (await response.json()) as Collection<F>;
    if (required) throw new Error(`${file}: HTTP ${response.status}`);
    return emptyCollection<F>();
  }
  const [properties, patches, trails, occurrences, field] = await Promise.all([
    load<PropertyFeature>(LEXINGTON_FILES.properties, true),
    load<PatchFeature>(LEXINGTON_FILES.patches, true),
    load<TrailFeature>(LEXINGTON_FILES.trails, false),
    load<OccurrenceFeature>(LEXINGTON_FILES.occurrences, false),
    fetchFieldPatches(signal),
  ]);
  const inTown = { ...occurrences, features: occurrences.features.filter((f) => f.properties.in_lexington !== false) };
  return { properties, patches: mergePatches(patches, field), trails, occurrences: inTown };
}

export function currentSummaries(summaries: PropertySummary[], data: LexingtonData | null): PropertySummary[] {
  return data ? summarizeProperties(data.properties.features, data.patches.features, data.occurrences.features) : summaries;
}

export function patchPoint(patch: PatchFeature): LngLat {
  const { geometry } = patch;
  return geometry.type === "Point" ? [geometry.coordinates[0], geometry.coordinates[1]] : labelPoint(geometry, 8);
}

export const isStanding = (status: PatchStatus) => status === "active" || status === "monitoring";

export interface Visitable {
  id: string;
  kind: "patch" | "report";
  species: string;
  point: LngLat;
  property_id: string | null;
  area_m2: number | null;
}

export function visitables(data: LexingtonData): Map<string, Visitable> {
  const all = new Map<string, Visitable>();
  for (const patch of data.patches.features) {
    const p = patch.properties;
    all.set(p.id, { id: p.id, kind: "patch", species: p.species, point: patchPoint(patch), property_id: p.property_id, area_m2: p.area_m2 });
  }
  for (const report of data.occurrences.features) {
    const r = report.properties;
    if (!r.species) continue;
    const [lng, lat] = report.geometry.coordinates;
    all.set(r.id, { id: r.id, kind: "report", species: r.species, point: [lng, lat], property_id: r.property_id ?? null, area_m2: null });
  }
  return all;
}

type SpeciesCounts = Partial<Record<SpeciesKey, number>>;

export const STEWARD_PROPERTY_IDS: readonly string[] = ["turning-mill-pond", "wright-farm"];

export const recordCount = (s: PropertySummary) => s.patchCount + s.reportCount;

export function byStewardThenRecords(a: PropertySummary, b: PropertySummary) {
  const pin = (s: PropertySummary) => (STEWARD_PROPERTY_IDS.includes(s.id) ? STEWARD_PROPERTY_IDS.indexOf(s.id) : STEWARD_PROPERTY_IDS.length);
  return pin(a) - pin(b) || recordCount(b) - recordCount(a) || a.name.localeCompare(b.name);
}

export interface PropertySummary {
  id: string;
  name: string;
  town: string;
  area_m2: number;
  bbox: BBox;
  labelPoint: LngLat;
  patchCount: number;
  standingCount: number;
  bySpecies: SpeciesCounts;
  byStatus: Record<PatchStatus, number>;
  reportCount: number;
  reportsBySpecies: SpeciesCounts;
  lastVisit: string | null;
}

export function recordsBySpecies(summary: PropertySummary): SpeciesCounts {
  const total: SpeciesCounts = { ...summary.reportsBySpecies };
  for (const [species, count] of Object.entries(summary.bySpecies) as [SpeciesKey, number][]) {
    total[species] = (total[species] ?? 0) + count;
  }
  return total;
}

export function summarizeProperties(
  properties: PropertyFeature[],
  patches: PatchFeature[],
  reports: OccurrenceFeature[],
): PropertySummary[] {
  const patchesByProperty = Map.groupBy(patches, (p) => p.properties.property_id);
  const reportsByProperty = Map.groupBy(
    reports.filter((r) => r.properties.property_id && r.properties.species),
    (r) => r.properties.property_id!,
  );
  return properties
    .map(({ properties: p, geometry }) => {
      const own = patchesByProperty.get(p.id) ?? [];
      const reported = reportsByProperty.get(p.id) ?? [];
      const bySpecies: SpeciesCounts = {};
      const byStatus: PropertySummary["byStatus"] = { active: 0, monitoring: 0, treated: 0, cleared: 0 };
      let lastVisit: string | null = null;
      for (const { properties: patch } of own) {
        bySpecies[patch.species] = (bySpecies[patch.species] ?? 0) + 1;
        byStatus[patch.status]++;
        if (!lastVisit || patch.observed_at > lastVisit) lastVisit = patch.observed_at;
      }
      const reportsBySpecies: SpeciesCounts = {};
      for (const { properties: report } of reported) {
        reportsBySpecies[report.species!] = (reportsBySpecies[report.species!] ?? 0) + 1;
      }
      return {
        id: p.id,
        name: p.name,
        town: p.town,
        area_m2: p.area_m2,
        bbox: bboxOf(geometry),
        labelPoint: labelPoint(geometry),
        patchCount: own.length,
        standingCount: byStatus.active + byStatus.monitoring,
        bySpecies,
        byStatus,
        reportCount: reported.length,
        reportsBySpecies,
        lastVisit,
      };
    })
    .sort(
      (a, b) =>
        b.standingCount + b.reportCount - (a.standingCount + a.reportCount) || a.name.localeCompare(b.name),
    );
}
