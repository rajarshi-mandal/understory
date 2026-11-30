import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { StoryData } from "@/lib/story";

export interface StoryEnding {
  year: number;
  towns: number;
  sightings: number;
}

export function readStoryEnding(): StoryEnding {
  const file = join(process.cwd(), "public", "data", "story", "ma-slf.json");
  const data = JSON.parse(readFileSync(file, "utf8")) as Pick<StoryData, "years" | "townsByYear" | "sightingsByYear">;
  const year = Math.max(...data.years);
  return { year, towns: data.townsByYear[year] ?? 0, sightings: data.sightingsByYear[year] ?? 0 };
}
