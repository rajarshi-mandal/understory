"use client";

import { AnimatePresence, motion } from "motion/react";
import { Figures } from "@/components/ui/Figures";
import { Switch } from "@/components/ui/Switch";
import type { RemovalMethod } from "@/lib/contracts";
import { seriesAt } from "@/lib/forecast/raster";
import { FORECAST_BASE_YEAR, FORECAST_YEARS } from "@/lib/forecast/settings";
import type { SkipImpact } from "@/lib/forecast/skip";
import { formatNumber } from "@/lib/format";
import { REMOVAL_METHOD } from "@/lib/plan/removal";

export type SkipState = { status: "running" } | { status: "ready"; impact: SkipImpact } | { status: "failed" };

const spring = { type: "spring", duration: 0.4, bounce: 0.1 } as const;

function twoSignificant(value: number) {
  if (value < 100) return Math.round(value);
  const unit = 10 ** (Math.floor(Math.log10(value)) - 1);
  return Math.round(value / unit) * unit;
}

export function SkipWhatIf({
  state,
  yearsAhead,
  removal,
  onToggle,
}: {
  state: SkipState | null;
  yearsAhead: number;
  removal: RemovalMethod | undefined;
  onToggle: () => void;
}) {
  const horizon = yearsAhead > 0.02 ? yearsAhead : FORECAST_YEARS.at(-1)!;
  const year = Math.round(FORECAST_BASE_YEAR + horizon);
  const impact = state?.status === "ready" ? state.impact : null;
  const added = impact ? Math.max(0, seriesAt(impact.frames.horizons, impact.added_m2, horizon)) : 0;
  const shown = impact?.source === "browser" ? twoSignificant(added) : added;

  return (
    <section
      className={`rounded-2xl border p-4 transition-colors duration-500 ${
        state ? "border-lanternfly/40 bg-lanternfly/[0.05]" : "border-hairline"
      }`}
    >
      <div className="flex items-center justify-between gap-4">
        <h3 className="font-display text-[1.2rem] leading-tight tracking-[-0.01em]">What if we skip this patch?</h3>
        <Switch checked={state !== null} onChange={onToggle} label="What if we skip this patch?" />
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={state?.status ?? "off"}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6 }}
          transition={spring}
        >
          {state === null ? (
            <p className="mt-2 text-[0.8rem] leading-relaxed text-fg-muted">
              Simulate the ground it takes if nobody clears it this fall.
            </p>
          ) : state.status === "running" ? (
            <p className="mt-3 flex items-center gap-2.5 text-[0.82rem] text-fg-muted">
              <span className="size-3.5 animate-spin rounded-full border-2 border-hairline-strong border-t-lanternfly" />
              Simulating futures with and without it…
            </p>
          ) : state.status === "ready" ? (
            <div className="mt-3">
              <p className="font-mono tabular text-[1.9rem] leading-none tracking-[-0.04em] text-lanternfly">
                +<Figures>{formatNumber(shown)}</Figures>
                <span className="ml-1 text-[0.45em] tracking-normal text-fg-muted">m²</span>
              </p>
              <p className="mt-2 text-[0.8rem] leading-relaxed text-fg-muted">
                more invaded ground by {year} than if it’s {removal ? REMOVAL_METHOD[removal].done : "cleared"} this fall. The
                map shows this visually.
              </p>
            </div>
          ) : (
            <p className="mt-3 text-[0.8rem] text-fg-muted">This forecast couldn’t run here. Try again in a moment.</p>
          )}
        </motion.div>
      </AnimatePresence>
    </section>
  );
}
