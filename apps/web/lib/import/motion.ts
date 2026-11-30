import type { CommittedPatch } from "./types";

export const FLY_MS = 1500;
export const PIN_STAGGER_MS = 90;
const HOLD_MS = 1800;

export interface TourStop {
  propertyId: string | null;
  patches: CommittedPatch[];
  departMs: number;
  arriveMs: number;
}

export interface Tour {
  stops: TourStop[];
  dropAt: Map<string, number>;
  endMs: number;
}

export function commitTour(patches: CommittedPatch[], reducedMotion = false): Tour {
  const byProperty = Map.groupBy(patches, (p) => p.property_id);
  const groups = [...byProperty.entries()].sort((a, b) => b[1].length - a[1].length || String(a[0]).localeCompare(String(b[0])));
  const stops: TourStop[] = [];
  const dropAt = new Map<string, number>();
  let t = 0;
  for (const [propertyId, members] of groups) {
    const arriveMs = reducedMotion ? 0 : t + FLY_MS;
    stops.push({ propertyId, patches: members, departMs: t, arriveMs });
    members.forEach((p, i) => dropAt.set(p.id, reducedMotion ? 0 : arriveMs + i * PIN_STAGGER_MS));
    t = arriveMs + members.length * PIN_STAGGER_MS + HOLD_MS;
  }
  return { stops, dropAt, endMs: reducedMotion ? 0 : t };
}
