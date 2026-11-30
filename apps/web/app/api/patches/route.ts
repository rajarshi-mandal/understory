import { connection } from "next/server";
import { callApi, demoSessionOf } from "@/lib/api/upstream";
import type { Collection, PatchFeature } from "@/lib/contracts";

const relink = (url: string) => (url.startsWith("photos/") ? `/api/${url}` : url);

export async function GET(request: Request) {
  await connection();
  const result = await callApi("/patches", { timeoutMs: 4_000, session: demoSessionOf(request) });
  if (!result.ok) return Response.json(result.body, { status: result.status });
  const live = result.body as Collection<PatchFeature>;
  const features = live.features
    .filter((f) => f.properties?.property_id && f.properties?.decision)
    .map((f) => ({ ...f, properties: { ...f.properties, photos: f.properties.photos.map((p) => ({ ...p, url: relink(p.url) })) } }));
  return Response.json({ type: "FeatureCollection", features });
}
