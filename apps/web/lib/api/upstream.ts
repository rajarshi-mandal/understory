import type { ApiError } from "@/lib/contracts";

export const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/+$/, "");

export type UpstreamResult = { ok: true; body: unknown } | { ok: false; status: number; body: ApiError };

export const demoSessionOf = (request: Request) => request.headers.get("x-demo-session");

export async function callApi(
  path: string,
  init: { method?: "GET" | "POST"; body?: unknown; timeoutMs: number; session?: string | null },
): Promise<UpstreamResult> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (init.session) headers["X-Demo-Session"] = init.session;
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: init.method ?? "GET",
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      signal: AbortSignal.timeout(init.timeoutMs),
      cache: "no-store",
    });
  } catch (error) {
    console.error(`Understory API ${path} unreachable:`, (error as Error).message);
    return { ok: false, status: 503, body: { error: "api_unavailable", message: "The Understory API isn't reachable." } };
  }
  const body: unknown = await response.json().catch(() => null);
  if (response.ok && body !== null) return { ok: true, body };
  const error = isApiError(body) ? body : { error: "bad_gateway", message: `The Understory API answered HTTP ${response.status}.` };
  return { ok: false, status: response.ok ? 502 : response.status, body: error };
}

function isApiError(body: unknown): body is ApiError {
  return typeof body === "object" && body !== null && typeof (body as ApiError).error === "string";
}

export const errorResponse = (status: number, error: string, message: string) =>
  Response.json({ error, message } satisfies ApiError, { status });
