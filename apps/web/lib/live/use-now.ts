"use client";

import { useSyncExternalStore } from "react";

const clocks = new Map<number, { now: number; subscribe: (listener: () => void) => () => void }>();

function clock(ms: number) {
  let entry = clocks.get(ms);
  if (!entry) {
    const listeners = new Set<() => void>();
    let timer: number | undefined;
    const tick = () => {
      entry!.now = Date.now();
      for (const listener of listeners) listener();
    };
    entry = {
      now: 0,
      subscribe(listener) {
        listeners.add(listener);
        if (timer === undefined) {
          timer = window.setInterval(tick, ms);
          queueMicrotask(tick);
        }
        return () => {
          listeners.delete(listener);
          if (!listeners.size) {
            window.clearInterval(timer);
            timer = undefined;
          }
        };
      },
    };
    clocks.set(ms, entry);
  }
  return entry;
}

export function useNow(ms: number) {
  const entry = clock(ms);
  return useSyncExternalStore(entry.subscribe, () => entry.now, () => 0);
}
