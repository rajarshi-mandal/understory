import type { RemovalMethod } from "@/lib/contracts";
import type { ProbabilityFrames } from "@/lib/forecast/raster";

export interface SimJob {
  id: number;
  propertyId: string;
  species: string[];
  habitatSource: string;
  patches: string;
  removed: string[];
  removalMethods: Record<string, RemovalMethod>;
  nSims: number;
  seed: number;
  horizonYears: number;
}

export interface SimOutput extends ProbabilityFrames {
  expected_m2: number[];
  elapsedMs: number;
}

export type SimReply = ({ ok: true } & SimOutput & { id: number }) | { ok: false; id: number; error: string };
