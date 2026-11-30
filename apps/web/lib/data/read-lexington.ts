import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { Collection, OccurrenceFeature, PatchFeature, PropertyFeature } from "@/lib/contracts";
import { LEXINGTON_FILES, summarizeProperties, type PropertySummary } from "./lexington";

const DATA_DIR = join(process.cwd(), "public", "data", "lexington");

function read<F extends PropertyFeature | PatchFeature | OccurrenceFeature>(file: string): Collection<F> {
  const path = join(DATA_DIR, file);
  return existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : { type: "FeatureCollection", features: [] };
}

export function readPropertySummaries(): PropertySummary[] {
  return summarizeProperties(
    read<PropertyFeature>(LEXINGTON_FILES.properties).features,
    read<PatchFeature>(LEXINGTON_FILES.patches).features,
    read<OccurrenceFeature>(LEXINGTON_FILES.occurrences).features,
  );
}
