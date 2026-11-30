import { withDemoSession } from "@/lib/api/demo-session";
import { apiStatus, type DataSource } from "@/lib/api/status";
import type { ApiError, PlanRequest, PlanResponse } from "@/lib/contracts";
import { bakedManifest, bakedUrl } from "@/lib/data/baked";
import { planKey } from "./presets";

export interface PlanResult {
  plan: PlanResponse;
  source: DataSource;
}

export class PlanRejected extends Error {}

export class PlannerOffline extends Error {}

export async function bakedPlanKeys(): Promise<Set<string>> {
  const manifest = await bakedManifest();
  return new Set(Object.values(manifest?.plans ?? {}).map((entry) => planKey(entry.request)));
}

export async function requestPlan(request: PlanRequest): Promise<PlanResult> {
  const status = await apiStatus();
  if (status.api && status.planner) {
    const response = await fetch("/api/plan", {
      method: "POST",
      headers: withDemoSession({ "Content-Type": "application/json" }),
      body: JSON.stringify(request),
    });
    const body = (await response.json().catch(() => null)) as PlanResponse | ApiError | null;
    if (response.ok && body) return { plan: body as PlanResponse, source: "live" };
    if (response.status < 500) {
      const error = body as ApiError | null;
      throw new PlanRejected([error?.message, ...(error?.problems ?? [])].filter(Boolean).join(" ") || `HTTP ${response.status}`);
    }
  }
  const key = planKey(request);
  const entry = Object.values((await bakedManifest())?.plans ?? {}).find((plan) => planKey(plan.request) === key);
  if (!entry) throw new PlannerOffline("The live planner isn't running, and this workday wasn't precomputed.");
  const response = await fetch(bakedUrl(entry.file));
  if (!response.ok) throw new PlannerOffline(`${entry.file}: HTTP ${response.status}`);
  return { plan: (await response.json()) as PlanResponse, source: "baked" };
}
