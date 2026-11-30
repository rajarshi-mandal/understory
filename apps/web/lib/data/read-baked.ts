import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { BakedManifest } from "./baked";
import type { BakedForecast } from "@/lib/forecast/raster";

const BAKED_DIR = join(process.cwd(), "public", "data", "baked");

export function readBakedForecast(propertyId: string): BakedForecast | null {
  const manifestFile = join(BAKED_DIR, "manifest.json");
  if (!existsSync(manifestFile)) return null;
  const manifest = JSON.parse(readFileSync(manifestFile, "utf8")) as BakedManifest;
  const path = manifest.forecasts[propertyId]?.base;
  return path ? (JSON.parse(readFileSync(join(BAKED_DIR, path), "utf8")) as BakedForecast) : null;
}
