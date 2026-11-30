"use client";

import { useEffect, useState } from "react";
import { apiStatus } from "@/lib/api/status";
import { useElapsedSeconds } from "@/lib/hooks/use-elapsed";
import { startDemoWorkday } from "./client";
import { DEMO_SPEED } from "./format";

export function useDemoWorkday(onStarted: (workdayId: string) => void) {
  const [state, setState] = useState<"idle" | "starting" | string>("idle");
  const [offered, setOffered] = useState(false);
  const seconds = useElapsedSeconds(state === "starting");
  useEffect(() => {
    apiStatus().then((status) => setOffered(Boolean(status.demo)));
  }, []);
  const start = () => {
    setState("starting");
    startDemoWorkday().then(
      (started) => onStarted(started.workday_id),
      (error: unknown) => setState(error instanceof Error ? error.message : "The demo workday couldn’t start."),
    );
  };
  const starting = state === "starting";
  return {
    offered,
    starting,
    start,
    label: starting ? `Planning the demo workday… ${seconds} s` : "Watch a demo workday!",
    note: starting
      ? seconds < 30
        ? "Planning a workday for five on Turning Mill Pond, then sending the crew out. Usually under 20 seconds."
        : "Still working, the server may be busy with another visitor’s plan."
      : state !== "idle"
        ? state
        : `Shown at ${DEMO_SPEED}× speed.`,
  };
}
