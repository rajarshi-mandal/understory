export interface ApiStatus {
  api: boolean;
  planner: boolean;
  demo?: boolean;
  commit?: string | null;
  apiCommit?: string | null;
}

export type DataSource = "live" | "baked";

const OFFLINE: ApiStatus = { api: false, planner: false };
let probe: Promise<ApiStatus> | null = null;

export function apiStatus(): Promise<ApiStatus> {
  probe ??= fetch("/api/status")
    .then((response) => (response.ok ? (response.json() as Promise<ApiStatus>) : OFFLINE))
    .catch(() => OFFLINE);
  return probe;
}
