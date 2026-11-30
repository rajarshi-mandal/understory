"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { importApi, ImportError } from "./client";
import type { GroupsReply, ImportPhoto, ImportState, PlantGroup } from "./types";

const FAST_POLL_MS = 900;
const SLOW_POLL_MS = 5000;

function share<T extends PlantGroup | ImportPhoto>(previous: T[] | undefined, next: T[]): T[] {
  if (!previous) return next;
  const old = new Map(previous.map((item) => [item.id, item]));
  return next.map((item) => {
    const before = old.get(item.id);
    return before && JSON.stringify(before) === JSON.stringify(item) ? before : item;
  });
}

export function useImport(importId: string | null) {
  const [state, setState] = useState<ImportState | null>(null);
  const [error, setError] = useState<ImportError | null>(null);
  const version = useRef(-1);
  const pendingEdits = useRef(0);

  const apply = useCallback((next: ImportState) => {
    version.current = next.version;
    setState((previous) => ({
      ...next,
      groups: share(previous?.groups, next.groups),
      photos: share(previous?.photos, next.photos),
    }));
  }, []);

  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      if (!importId) return;
      const next = await importApi.state(importId, signal);
      if (pendingEdits.current === 0) apply(next);
    },
    [importId, apply],
  );

  useEffect(() => {
    if (!importId) return;
    const controller = new AbortController();
    let timer = 0;
    let stage: ImportState["stage"] | null = null;
    const tick = async () => {
      try {
        if (version.current < 0) {
          const first = await importApi.state(importId, controller.signal);
          apply(first);
          stage = first.stage;
        } else {
          const status = await importApi.status(importId, controller.signal);
          stage = status.stage;
          if (status.version !== version.current && pendingEdits.current === 0) await refresh(controller.signal);
        }
        setError(null);
      } catch (e) {
        if ((e as Error).name === "AbortError") return;
        setError(e instanceof ImportError ? e : new ImportError(String(e), 0, "error"));
      }
      if (!controller.signal.aborted) timer = window.setTimeout(tick, stage === "ready" ? SLOW_POLL_MS : FAST_POLL_MS);
    };
    version.current = -1;
    tick();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [importId, apply, refresh]);

  const edit = useCallback(
    async (optimistic: (groups: PlantGroup[]) => PlantGroup[], request: () => Promise<GroupsReply>) => {
      let before: ImportState | null = null;
      setState((current) => {
        before = current;
        return current ? { ...current, groups: optimistic(current.groups) } : current;
      });
      pendingEdits.current += 1;
      try {
        const reply = await request();
        version.current = reply.version;
        setState((current) =>
          current ? { ...current, groups: share(current.groups, reply.groups), summary: reply.summary, version: reply.version } : current,
        );
        return reply;
      } catch (e) {
        if (before) setState(before);
        throw e;
      } finally {
        pendingEdits.current -= 1;
      }
    },
    [],
  );

  return { state, error, refresh, edit, setState: apply };
}
