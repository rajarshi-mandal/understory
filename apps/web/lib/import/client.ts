import { withDemoSession, withDemoSessionParam } from "@/lib/api/demo-session";
import type { ApiError } from "@/lib/contracts";
import type { PickedFile } from "./files";
import type { CommitSummary, GroupsReply, ImportListItem, ImportState, ImportStatus } from "./types";

const BASE = "/api/imports";

export class ImportError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly problems: string[] = [],
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: { method?: "GET" | "POST"; body?: unknown; signal?: AbortSignal }): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method: init?.method ?? "GET",
      headers: withDemoSession(init?.body === undefined ? undefined : { "Content-Type": "application/json" }),
      body: init?.body === undefined ? undefined : JSON.stringify(init.body),
      signal: init?.signal,
      cache: "no-store",
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ImportError("The Understory API isn't reachable.", 503, "api_unavailable");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const e = (body ?? {}) as Partial<ApiError>;
    throw new ImportError(e.message ?? `HTTP ${response.status}`, response.status, e.error ?? "error", e.problems ?? []);
  }
  return body as T;
}

export const importApi = {
  list: (signal?: AbortSignal) => call<ImportListItem[]>("", { signal }),
  create: (name: string) => call<ImportState>("", { method: "POST", body: { name } }),
  state: (id: string, signal?: AbortSignal) => call<ImportState>(`/${id}`, { signal }),
  status: (id: string, signal?: AbortSignal) => call<ImportStatus>(`/${id}/status`, { signal }),
  analyze: (id: string) => call<ImportStatus>(`/${id}/analyze`, { method: "POST" }),
  retry: (id: string) => call<{ queued: number }>(`/${id}/classify`, { method: "POST" }),
  review: (id: string, group: string, body: { label?: string; unsure?: boolean; clear?: boolean; notes?: string }) =>
    call<GroupsReply>(`/${id}/groups/${group}/review`, { method: "POST", body }),
  condition: (id: string, group: string, body: { session?: string; tags?: string[] }) =>
    call<GroupsReply>(`/${id}/groups/${group}/condition`, { method: "POST", body }),
  setProperty: (id: string, group: string, propertyId: string | null) =>
    call<GroupsReply>(`/${id}/groups/${group}/property`, { method: "POST", body: { property_id: propertyId } }),
  split: (id: string, group: string, photoIds: string[]) =>
    call<GroupsReply>(`/${id}/groups/${group}/split`, { method: "POST", body: { photo_ids: photoIds } }),
  merge: (id: string, group: string, withGroupId?: string) =>
    call<GroupsReply>(`/${id}/groups/${group}/merge`, { method: "POST", body: { with_group_id: withGroupId ?? null } }),
  link: (id: string, group: string, plantId: string | null) =>
    call<GroupsReply>(`/${id}/groups/${group}/link`, {
      method: "POST",
      body: { plant_id: plantId, source: plantId ? "suggested" : "manual" },
    }),
  commit: (id: string) => call<CommitSummary>(`/${id}/commit`, { method: "POST" }),
  discard: (id: string) => call<{ id: string }>(`/${id}/discard`, { method: "POST" }),
};

export const apiImage = (path: string) => withDemoSessionParam(`/api/${path}`);

export const displayUrl = (importId: string, photoId: string) =>
  withDemoSessionParam(`${BASE}/${importId}/photos/${photoId}/display.jpg`);

export interface UploadProgress {
  files: number;
  sent: number;
  bytes: number;
  sentBytes: number;
  skipped: string[];
}

const BATCH_FILES = 8;
const BATCH_BYTES = 48 * 1024 * 1024;
const PARALLEL = 2;

function batches(files: PickedFile[]): PickedFile[][] {
  const out: PickedFile[][] = [];
  let current: PickedFile[] = [];
  let size = 0;
  for (const item of files) {
    if (current.length && (current.length >= BATCH_FILES || size + item.file.size > BATCH_BYTES)) {
      out.push(current);
      current = [];
      size = 0;
    }
    current.push(item);
    size += item.file.size;
  }
  if (current.length) out.push(current);
  return out;
}

function send(id: string, files: PickedFile[], onBytes: (loaded: number) => void, signal: AbortSignal) {
  return new Promise<{ added: unknown[]; skipped: { filename: string }[] }>((resolve, reject) => {
    const form = new FormData();
    for (const { file, path } of files) form.append("files", file, path);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", withDemoSessionParam(`${BASE}/${id}/photos`));
    xhr.responseType = "json";
    xhr.upload.onprogress = (event) => onBytes(event.loaded);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.response);
      else {
        const e = (xhr.response ?? {}) as Partial<ApiError>;
        reject(new ImportError(e.message ?? `Upload failed (HTTP ${xhr.status})`, xhr.status, e.error ?? "upload_failed"));
      }
    };
    xhr.onerror = () => reject(new ImportError("The upload was interrupted.", 0, "network"));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(form);
  });
}

export async function uploadPhotos(
  id: string,
  files: PickedFile[],
  onProgress: (progress: UploadProgress) => void,
  signal: AbortSignal,
): Promise<UploadProgress> {
  const queue = batches(files);
  const total = files.reduce((sum, f) => sum + f.file.size, 0);
  const progress: UploadProgress = { files: files.length, sent: 0, bytes: total, sentBytes: 0, skipped: [] };
  const inFlight = new Map<number, number>();
  let done = 0;
  const report = () => {
    progress.sentBytes = done + [...inFlight.values()].reduce((a, b) => a + b, 0);
    onProgress({ ...progress });
  };
  let next = 0;
  const worker = async () => {
    while (next < queue.length) {
      const index = next++;
      const batch = queue[index];
      const result = await send(id, batch, (loaded) => {
        inFlight.set(index, loaded);
        report();
      }, signal);
      inFlight.delete(index);
      done += batch.reduce((sum, f) => sum + f.file.size, 0);
      progress.sent += batch.length;
      progress.skipped.push(...result.skipped.map((s) => s.filename));
      report();
    }
  };
  await Promise.all(Array.from({ length: Math.min(PARALLEL, queue.length) }, worker));
  return progress;
}
