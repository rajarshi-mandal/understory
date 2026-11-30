import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

export interface VolunteerPhoto {
  src: string;
  width: number;
  height: number;
  alt: string;
  label?: string;
  marks?: [number, number, number, number][];
}

export interface VolunteerPhotos {
  caption: string | string[] | null;
  photos: VolunteerPhoto[];
}

const MANIFEST = join(process.cwd(), "public", "photos", "volunteers", "manifest.json");

export function readVolunteerPhotos(): VolunteerPhotos {
  return existsSync(MANIFEST) ? (JSON.parse(readFileSync(MANIFEST, "utf8")) as VolunteerPhotos) : { caption: null, photos: [] };
}
