import { withDemoSession, withDemoSessionParam } from "@/lib/api/demo-session";
import type { ApiError } from "@/lib/contracts";
import { DEMO_SPEED } from "./format";
import type { Message, MessageKind, Reminder, ReminderStatus, Volunteer, WorkdayCreate, WorkdayDetail } from "./types";

export const LIVE_API = "/api/live";

export class LiveApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: { method?: "GET" | "POST" | "PUT"; body?: unknown; signal?: AbortSignal }): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${LIVE_API}/${path}`, {
      method: init?.method ?? "GET",
      headers: withDemoSession(
        init?.body === undefined ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
      ),
      body: init?.body === undefined ? undefined : JSON.stringify(init.body),
      signal: init?.signal,
      cache: "no-store",
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new LiveApiError("The site can’t reach its server.", 0, "network");
  }
  const body = (await response.json().catch(() => null)) as T | ApiError | null;
  if (response.ok && body !== null) return body as T;
  const error = body as ApiError | null;
  const detail = [error?.message, ...(error?.problems ?? []).slice(0, 3)].filter(Boolean).join(" · ");
  throw new LiveApiError(detail || `HTTP ${response.status}`, response.status, error?.error ?? "error");
}

export const photoUrl = (photoUrlFromApi: string) => withDemoSessionParam(`${LIVE_API}/${photoUrlFromApi}`);

export const startDemoWorkday = () =>
  call<{ workday_id: string; speed: number }>("demo/workday", { method: "POST", body: { speed: DEMO_SPEED } });

export const listVolunteers = (signal?: AbortSignal) => call<Volunteer[]>("volunteers", { signal });

export const putVolunteer = (id: string, body: Omit<Volunteer, "id" | "color"> & { color?: string }) =>
  call<Volunteer>(`volunteers/${encodeURIComponent(id)}`, { method: "PUT", body });

export const listWorkdays = (signal?: AbortSignal) => call<WorkdayDetail[]>("workdays", { signal });

export const getWorkday = (id: string, signal?: AbortSignal) => call<WorkdayDetail>(`workdays/${id}`, { signal });

export const createWorkday = (body: WorkdayCreate) => call<WorkdayDetail>("workdays", { method: "POST", body });

export const replanWorkday = (id: string, body: Partial<WorkdayCreate> = {}) =>
  call<WorkdayDetail>(`workdays/${id}/replan`, { method: "POST", body });

export const publishWorkday = (id: string) => call<WorkdayDetail>(`workdays/${id}/publish`, { method: "POST" });

export const startWorkday = (id: string) => call<WorkdayDetail>(`workdays/${id}/start`, { method: "POST" });

export const endWorkday = (id: string) => call<WorkdayDetail>(`workdays/${id}/end`, { method: "POST" });

export const sendMessage = (workdayId: string, body: { from_id: string; to_id: string | null; kind: MessageKind; body: string }) =>
  call<Message>(`workdays/${workdayId}/messages`, { method: "POST", body });

export const markRead = (workdayId: string, messageId: string, volunteerId: string) =>
  call<Message>(`workdays/${workdayId}/messages/${messageId}/read`, { method: "POST", body: { volunteer_id: volunteerId } });

export const listReminders = (signal?: AbortSignal) => call<Reminder[]>("reminders", { signal });

export const updateReminder = (id: string, status: ReminderStatus) =>
  call<Reminder>(`reminders/${encodeURIComponent(id).replaceAll("%3A", ":")}`, { method: "PUT", body: { status } });

export function volunteerId(name: string, taken: ReadonlySet<string>) {
  const base = `v-${name.normalize("NFKD").replace(/[^\w\s-]/g, "").trim().toLowerCase().replace(/[\s_]+/g, "-").slice(0, 40) || "volunteer"}`;
  let id = base;
  for (let n = 2; taken.has(id); n++) id = `${base}-${n}`;
  return id;
}
