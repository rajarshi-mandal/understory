import { connection } from "next/server";
import type { ApiStatus } from "@/lib/api/status";
import { callApi } from "@/lib/api/upstream";

interface Health {
  status?: string;
  planner?: { status?: string };
  demo_sessions?: number | null;
  commit?: string | null;
}

export async function GET() {
  await connection();
  const result = await callApi("/health", { timeoutMs: 2_500 });
  const health = result.ok ? (result.body as Health) : null;
  const status: ApiStatus = {
    api: health?.status === "ok",
    planner: health?.planner?.status === "ok",
    demo: typeof health?.demo_sessions === "number",
    commit: process.env.UNDERSTORY_COMMIT ?? null,
    apiCommit: health?.commit ?? null,
  };
  return Response.json(status);
}
