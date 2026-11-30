"use client";

import { withDemoSessionParam } from "@/lib/api/demo-session";
import { useEffect, useReducer } from "react";
import { LIVE_API } from "./client";
import type { Demo, LocationPing, Message, Progress, TaskStatus, WorkdayDetail } from "./types";

export type Connection = "connecting" | "live" | "reconnecting" | "offline";

export interface LiveState {
  workday: WorkdayDetail | null;
  tasks: ReadonlyMap<string, Demo<TaskStatus>>;
  messages: ReadonlyMap<string, Demo<Message>>;
  locations: ReadonlyMap<string, Demo<LocationPing>>;
  progress: Demo<Progress> | null;
  demo: boolean;
  simulated: ReadonlySet<string>;
  connection: Connection;
  arrivals: readonly string[];
  ready: boolean;
}

type Action =
  | { type: "reset" }
  | { type: "connection"; connection: Connection }
  | { type: "workday"; data: Demo<WorkdayDetail> }
  | { type: "task"; data: Demo<TaskStatus> }
  | { type: "message"; data: Demo<Message>; live: boolean }
  | { type: "location"; data: Demo<LocationPing> }
  | { type: "progress"; data: Demo<Progress> };

type EventType = Exclude<Action["type"], "reset" | "connection">;

const INITIAL: LiveState = {
  workday: null,
  tasks: new Map(),
  messages: new Map(),
  locations: new Map(),
  progress: null,
  demo: false,
  simulated: new Set(),
  connection: "connecting",
  arrivals: [],
  ready: false,
};

function withSimulated(set: ReadonlySet<string>, id: string, demo: boolean) {
  if (set.has(id) === demo) return set;
  const next = new Set(set);
  if (demo) next.add(id);
  else next.delete(id);
  return next;
}

function reduce(state: LiveState, action: Action): LiveState {
  switch (action.type) {
    case "reset":
      return INITIAL;
    case "connection":
      return { ...state, connection: action.connection };
    case "workday": {
      const data = action.data;
      const tasks = new Map(state.tasks);
      for (const task of data.tasks ?? []) {
        const known = tasks.get(task.patch_id);
        if (!known || known.updated_at <= task.updated_at) tasks.set(task.patch_id, { ...task, demo: known?.demo ?? false });
      }
      const locations = data.status === "live" ? state.locations : new Map();
      return { ...state, workday: data, tasks, locations, demo: state.demo || data.demo };
    }
    case "task": {
      const tasks = new Map(state.tasks);
      tasks.set(action.data.patch_id, action.data);
      return { ...state, tasks, demo: state.demo || action.data.demo, simulated: withSimulated(state.simulated, action.data.volunteer_id, action.data.demo) };
    }
    case "message": {
      const fresh = action.live && !state.messages.has(action.data.id);
      const messages = new Map(state.messages);
      messages.set(action.data.id, action.data);
      return {
        ...state,
        messages,
        demo: state.demo || action.data.demo,
        arrivals: fresh ? [...state.arrivals.slice(-9), action.data.id] : state.arrivals,
      };
    }
    case "location": {
      if (state.workday && state.workday.status !== "live") return state;
      const locations = new Map(state.locations);
      const known = locations.get(action.data.volunteer_id);
      if (known && known.at > action.data.at) return state;
      locations.set(action.data.volunteer_id, action.data);
      return { ...state, locations, demo: state.demo || action.data.demo, simulated: withSimulated(state.simulated, action.data.volunteer_id, action.data.demo) };
    }
    case "progress": {
      let locations = state.locations;
      for (const entry of action.data.per_volunteer) {
        if (!entry.sharing && locations.has(entry.volunteer_id)) {
          if (locations === state.locations) locations = new Map(locations);
          (locations as Map<string, Demo<LocationPing>>).delete(entry.volunteer_id);
        }
      }
      return { ...state, progress: action.data, locations, demo: state.demo || action.data.demo, ready: true };
    }
  }
}

export function useLiveWorkday(workdayId: string | null): LiveState {
  const [state, dispatch] = useReducer(reduce, INITIAL);

  useEffect(() => {
    dispatch({ type: "reset" });
    if (!workdayId) return;
    let source: EventSource | null = null;
    let retry: number | undefined;
    let attempt = 0;
    let closed = false;
    let replaying = true;

    const open = () => {
      replaying = true;
      source = new EventSource(withDemoSessionParam(`${LIVE_API}/workdays/${workdayId}/events?role=leader`));
      source.onopen = () => {
        attempt = 0;
        dispatch({ type: "connection", connection: "live" });
      };
      source.onerror = () => {
        if (closed || !source) return;
        replaying = true;
        if (source.readyState === EventSource.CLOSED) {
          dispatch({ type: "connection", connection: "offline" });
          source.close();
          retry = window.setTimeout(open, Math.min(15_000, 1500 * 2 ** attempt++));
        } else {
          dispatch({ type: "connection", connection: "reconnecting" });
        }
      };
      const on = (type: EventType) => (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data);
          dispatch(type === "message" ? { type, data, live: !replaying } : ({ type, data } as Action));
        } catch (error) {
          console.error(`Bad ${type} event`, error);
        }
        if (type === "progress") replaying = false;
      };
      for (const type of ["workday", "task", "message", "location", "progress"] as const) {
        source.addEventListener(type, on(type));
      }
    };

    open();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      source?.close();
    };
  }, [workdayId]);

  return state;
}
