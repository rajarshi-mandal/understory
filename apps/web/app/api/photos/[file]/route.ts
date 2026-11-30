import { connection } from "next/server";
import { API_URL } from "@/lib/api/upstream";

const PHOTO = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.jpg$/;

export async function GET(request: Request, { params }: { params: Promise<{ file: string }> }) {
  await connection();
  const { file } = await params;
  if (!PHOTO.test(file)) return new Response(null, { status: 404 });
  try {
    const upstream = await fetch(`${API_URL}/photos/${file}`, { cache: "no-store", signal: request.signal });
    if (!upstream.ok) return new Response(null, { status: upstream.status });
    return new Response(upstream.body, {
      headers: { "content-type": "image/jpeg", "cache-control": "public, max-age=3600" },
    });
  } catch {
    return new Response(null, { status: 503 });
  }
}
