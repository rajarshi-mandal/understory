import { callApi, demoSessionOf, errorResponse } from "@/lib/api/upstream";

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return errorResponse(400, "invalid_json", "The request body must be JSON.");
  }
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    return errorResponse(400, "invalid_request", "Expected a PlanRequest object.");
  }
  const result = await callApi("/plan", { method: "POST", body, timeoutMs: 120_000, session: demoSessionOf(request) });
  return Response.json(result.body, { status: result.ok ? 200 : result.status });
}
