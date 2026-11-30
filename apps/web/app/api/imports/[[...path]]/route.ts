import { connection } from "next/server";
import { API_URL } from "@/lib/api/upstream";

const ALLOWED = /^(?:vision|imp-\d{8}-[0-9a-f]{6}(?:\/[A-Za-z0-9._-]+)*)?$/;
const PASS_HEADERS = ["content-type", "cache-control"];

async function forward(request: Request, path: string[] | undefined) {
  await connection();
  const sub = (path ?? []).join("/");
  if (!ALLOWED.test(sub)) {
    return Response.json({ error: "not_found", message: "No such import endpoint." }, { status: 404 });
  }
  const search = new URL(request.url).search;
  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers: {
      accept: request.headers.get("accept") ?? "*/*",
      ...(request.headers.get("x-demo-session") ? { "x-demo-session": request.headers.get("x-demo-session") as string } : {}),
    },
    cache: "no-store",
    signal: request.signal,
  };
  if (request.method === "POST") {
    (init.headers as Record<string, string>)["content-type"] = request.headers.get("content-type") ?? "application/json";
    init.body = request.body;
    init.duplex = "half";
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/imports${sub ? `/${sub}` : ""}${search}`, init);
  } catch (error) {
    if ((error as Error).name === "AbortError") return new Response(null, { status: 499 });
    console.error("Understory API /imports unreachable:", (error as Error).message);
    return Response.json(
      { error: "api_unavailable", message: "The Understory API isn't reachable. Start it with services/api/scripts/dev.sh." },
      { status: 503 },
    );
  }
  const headers = new Headers();
  for (const name of PASS_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers });
}

type Context = { params: Promise<{ path?: string[] }> };

export async function GET(request: Request, { params }: Context) {
  return forward(request, (await params).path);
}

export async function POST(request: Request, { params }: Context) {
  return forward(request, (await params).path);
}
