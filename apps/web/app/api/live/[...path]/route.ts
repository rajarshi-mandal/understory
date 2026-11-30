import { connection } from "next/server";
import { API_URL } from "@/lib/api/upstream";

const ID = "[A-Za-z0-9][A-Za-z0-9._:-]{0,127}";
const ALLOWED = new RegExp(
  "^(?:" +
    [
      `volunteers(?:/${ID})?`,
      `workdays(?:/${ID}(?:/(?:replan|publish|start|end|progress|events|sharing|locations|messages(?:/${ID}/read)?|tasks/${ID}))?)?`,
      `reminders(?:/rem:[A-Za-z0-9._:-]{1,200})?`,
      `demo/workday`,
      `photos/[A-Za-z0-9][A-Za-z0-9._-]{0,127}\\.jpg`,
    ].join("|") +
    ")$",
);
const PASS_REQUEST = ["accept", "content-type", "last-event-id", "x-demo-session"];
const PASS_RESPONSE = ["content-type", "cache-control"];

const coordinatorKey = () => process.env.UNDERSTORY_COORDINATOR_KEY || "dev";

async function forward(request: Request, path: string[]) {
  await connection();
  const sub = path.join("/");
  if (!ALLOWED.test(sub)) return Response.json({ error: "not_found", message: "No such endpoint." }, { status: 404 });

  const headers = new Headers({ "X-Coordinator-Key": coordinatorKey() });
  for (const name of PASS_REQUEST) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const init: RequestInit = { method: request.method, headers, cache: "no-store", signal: request.signal };
  if (request.method !== "GET") init.body = await request.text();

  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/${sub}${new URL(request.url).search}`, init);
  } catch (error) {
    if (request.signal.aborted || (error as Error).name === "AbortError") return new Response(null, { status: 499 });
    console.error(`Understory API /${sub} unreachable:`, (error as Error).message);
    return Response.json(
      { error: "api_unavailable", message: "The Understory API isn't reachable. Start it with services/api/scripts/dev.sh." },
      { status: 503 },
    );
  }
  const out = new Headers();
  for (const name of PASS_RESPONSE) {
    const value = upstream.headers.get(name);
    if (value) out.set(name, value);
  }
  if (out.get("content-type")?.startsWith("text/event-stream")) {
    out.set("cache-control", "no-cache, no-transform");
    out.set("x-accel-buffering", "no");
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

type Context = { params: Promise<{ path: string[] }> };

export async function GET(request: Request, { params }: Context) {
  return forward(request, (await params).path);
}

export async function POST(request: Request, { params }: Context) {
  return forward(request, (await params).path);
}

export async function PUT(request: Request, { params }: Context) {
  return forward(request, (await params).path);
}
