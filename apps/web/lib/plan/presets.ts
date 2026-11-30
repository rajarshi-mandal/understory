import type { PlanRequest, Volunteer } from "@/lib/contracts";

export interface PlanPreset {
  id: string;
  label: string;
  detail: string;
  request: PlanRequest;
}

const DATE = "2026-10-17";
const PILOT_PROPERTIES = ["turning-mill-pond", "wright-farm"];

export const ROSTER: Volunteer[] = [
  { id: "v1", name: "Emma", skills: ["hand_pull", "cut", "herbicide_licensed"] },
  { id: "v2", name: "Jonah", skills: ["hand_pull"] },
  { id: "v3", name: "Maya", skills: ["hand_pull", "cut"] },
  { id: "v4", name: "Sam", skills: ["hand_pull", "cut", "herbicide_licensed"] },
  { id: "v5", name: "Eli", skills: ["hand_pull", "cut"] },
  { id: "v6", name: "Rosa", skills: ["hand_pull"] },
  { id: "v7", name: "Theo", skills: ["hand_pull", "cut"] },
  { id: "v8", name: "Ana", skills: ["hand_pull"] },
  { id: "v9", name: "Ben", skills: ["hand_pull", "cut", "herbicide_licensed"] },
  { id: "v10", name: "Chloe", skills: ["hand_pull", "cut"] },
  { id: "v11", name: "Owen", skills: ["hand_pull"] },
  { id: "v12", name: "Grace", skills: ["hand_pull", "cut"] },
];

const crewOf = (size: number) => ROSTER.slice(0, size);

const request = (property_ids: string[], volunteers: Volunteer[], hours: number): PlanRequest => ({
  property_ids,
  date: DATE,
  volunteers,
  minutes_available: hours * 60,
  objective: "prevented_spread",
});

export const PLAN_PRESETS: PlanPreset[] = [
  {
    id: "solo-2h",
    label: "One steward · 2 h",
    detail: "A licensed steward on their own",
    request: request(["turning-mill-pond"], crewOf(1), 2),
  },
  {
    id: "pair-2h",
    label: "Pair · 2 h",
    detail: "Applicator + helper",
    request: request(["turning-mill-pond"], crewOf(2), 2),
  },
  {
    id: "crew-3h",
    label: "Crew of 4 · 3 h",
    detail: "A typical Saturday",
    request: request(["turning-mill-pond"], crewOf(4), 3),
  },
  {
    id: "six-4h",
    label: "Six · 4 h",
    detail: "Turning Mill Pond and Wright Farm",
    request: request(PILOT_PROPERTIES, crewOf(6), 4),
  },
];

export const DEFAULT_PRESET = PLAN_PRESETS[1];

export function planKey(request: PlanRequest): string {
  return JSON.stringify([
    request.property_ids.toSorted(),
    request.date,
    request.minutes_available,
    request.volunteers.map((v) => [v.name, v.skills.toSorted()]),
  ]);
}
