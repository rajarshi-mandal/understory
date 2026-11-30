const STORAGE_KEY = "understory-demo-session";
export const DEMO_SESSION_HEADER = "X-Demo-Session";
export const DEMO_SESSION_PARAM = "demo_session";

let id: string | null = null;

const fresh = () => crypto.randomUUID().replaceAll("-", "");

export function demoSessionId(): string | null {
  if (typeof window === "undefined") return null;
  if (id) return id;
  try {
    id = window.sessionStorage.getItem(STORAGE_KEY);
    if (!id) {
      id = fresh();
      window.sessionStorage.setItem(STORAGE_KEY, id);
    }
  } catch {
    id ??= fresh();
  }
  return id;
}

export function withDemoSession(headers?: HeadersInit): Headers {
  const out = new Headers(headers);
  const session = demoSessionId();
  if (session) out.set(DEMO_SESSION_HEADER, session);
  return out;
}

export function withDemoSessionParam(url: string): string {
  const session = demoSessionId();
  if (!session) return url;
  return `${url}${url.includes("?") ? "&" : "?"}${DEMO_SESSION_PARAM}=${session}`;
}
