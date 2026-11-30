"use client";

import { AnimatePresence, motion } from "motion/react";
import { useElapsedSeconds } from "@/lib/hooks/use-elapsed";

export function Spinner({ tone = "fg" }: { tone?: "fg" | "bg" }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block size-3.5 shrink-0 animate-spin rounded-full border-2 ${tone === "bg" ? "border-bg/30 border-t-bg" : "border-fg/20 border-t-fg"}`}
    />
  );
}

export function planningNote(seconds: number): string {
  return seconds < 30 ? "Crunching the numbers… (around 20 seconds)" : "Still working, the server may be busy with another visitor’s plan.";
}

export function MapStatus({ label, left = 0, right = 0 }: { label: string | null; left?: number; right?: number }) {
  const seconds = useElapsedSeconds(label !== null);
  return (
    <div className="pointer-events-none absolute top-[84px] z-20 flex justify-center px-4" style={{ left, right }}>
      <AnimatePresence>
        {label ? (
          <motion.div
            key="status"
            role="status"
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            className="glass flex items-center gap-3 rounded-full py-2.5 pr-4 pl-3.5"
          >
            <Spinner />
            <span className="text-[0.85rem] font-medium">{label}</span>
            <span aria-hidden="true" className="text-[0.8rem] text-fg-muted tabular-nums">
              {seconds} s
            </span>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
