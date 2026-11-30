"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Counter } from "@/components/ui/Counter";
import { SpeciesDot } from "@/components/ui/Species";
import type { CommitSummary, ImportState } from "@/lib/import/types";
import { commitTour, PIN_STAGGER_MS } from "@/lib/import/motion";
import { speciesInfo } from "@/lib/species";

export function CommitPanel({
  summary,
  state,
  onBack,
  onNew,
}: {
  summary: CommitSummary;
  state: ImportState;
  onBack: () => void;
  onNew: () => void;
}) {
  const [landed, setLanded] = useState(0);
  const patches = summary.patches;
  useEffect(() => {
    const tour = commitTour(patches, matchMedia("(prefers-reduced-motion: reduce)").matches);
    let total = 0;
    const timers = tour.stops.map((stop) => {
      total += stop.patches.length;
      const upTo = total;
      return window.setTimeout(() => setLanded(upTo), stop.arriveMs);
    });
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [patches]);

  const bySpecies = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of patches) counts.set(p.species, (counts.get(p.species) ?? 0) + 1);
    return [...counts].sort((a, b) => b[1] - a[1]);
  }, [patches]);
  const properties = [...new Set(patches.map((p) => p.property_id).filter(Boolean))];
  const missionHref = properties.length === 1 ? `/explore?property=${properties[0]}` : "/explore";
  const photos = summary.rows;

  return (
    <section className="glass pointer-events-auto flex max-h-[62dvh] flex-col overflow-hidden rounded-[1.6rem] md:max-h-full" aria-live="polite">
      <div className="no-scrollbar overflow-y-auto p-5 sm:p-6">
        <p className="eyebrow truncate">Committed · {state.name}</p>
        <div className="mt-3 flex items-end gap-3">
          <Counter
            value={landed}
            duration={(PIN_STAGGER_MS * Math.min(patches.length, 20) + 600) / 1000}
            className="font-display tabular text-[4.2rem] leading-[0.85] tracking-[-0.05em]"
          />
          <p className="pb-1 text-[1.02rem] leading-tight">
            invasive {patches.length === 1 ? "patch" : "patches"}
            <br />
            <span className="text-fg-muted">on the map</span>
          </p>
        </div>
        <p className="mt-3 text-[0.88rem] leading-relaxed text-fg-muted">
          {photos} photos became {summary.plants} plants, and every one was checked by you.{" "}
          {patches.filter((p) => p.created).length < patches.length ? "Existing patches were updated, not duplicated." : ""}
        </p>

        {bySpecies.length ? (
          <ul className="mt-4 space-y-1.5 border-t border-hairline pt-4">
            {bySpecies.map(([species, n]) => (
              <li key={species} className="flex items-center gap-2.5 text-[0.88rem]">
                <SpeciesDot species={species} />
                <span className="flex-1">{speciesInfo(species).label}</span>
                <span className="font-mono tabular text-fg-muted">{n}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-4 border-t border-hairline pt-4 text-[0.85rem] text-fg-muted">
            No invasive plants in this session: nothing new to map. The labels still go to the research set.
          </p>
        )}

        {summary.skipped.length || summary.warnings.length ? (
          <ul className="mt-3 space-y-1 text-[0.75rem] text-fg-faint">
            {summary.skipped.map((s) => (
              <li key={s.skipped}>
                {s.skipped}: {s.reason}
              </li>
            ))}
            {summary.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        ) : null}

        <div className="mt-5 grid grid-cols-2 gap-2">
          <Link
            href={missionHref}
            className="col-span-2 flex h-11 items-center justify-center rounded-full bg-fg text-[0.88rem] font-medium text-bg"
          >
            See them on the map
          </Link>
          <Link href="/planner" className="flex h-10 items-center justify-center rounded-full border border-hairline-strong text-[0.82rem]">
            Plan a workday
          </Link>
          <button type="button" onClick={onNew} className="h-10 rounded-full border border-hairline-strong text-[0.82rem]">
            New import
          </button>
          <button
            type="button"
            onClick={onBack}
            className="col-span-2 h-9 text-[0.78rem] text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg"
          >
            Back to the review
          </button>
        </div>
      </div>
    </section>
  );
}
