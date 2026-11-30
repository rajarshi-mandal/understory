"use client";

import { useDeferredValue, useMemo, useState } from "react";
import { SpeciesDot } from "@/components/ui/Species";
import { byStewardThenRecords, recordCount, recordsBySpecies, type PropertySummary } from "@/lib/data/lexington";
import { acresOf } from "@/lib/data/official-acres";
import { formatAcreage, formatNumber } from "@/lib/format";
import { speciesInfo, TARGET_SPECIES, type SpeciesKey } from "@/lib/species";

const OTHER_PLANTS = speciesInfo("other_invasive").color;

function CompositionBar({ summary }: { summary: PropertySummary }) {
  const counts = recordsBySpecies(summary);
  const segments: { key: string; count: number; color: string }[] = TARGET_SPECIES.flatMap((species) =>
    counts[species] ? [{ key: species, count: counts[species]!, color: speciesInfo(species).color }] : [],
  );
  const others = (Object.entries(counts) as [SpeciesKey, number][])
    .filter(([species]) => !(TARGET_SPECIES as readonly string[]).includes(species))
    .reduce((sum, [, n]) => sum + n, 0);
  if (others) segments.push({ key: "other", count: others, color: OTHER_PLANTS });
  if (!segments.length) return <div className="h-1.5 rounded-full bg-hairline" />;
  return (
    <div className="flex h-1.5 gap-px overflow-hidden rounded-full">
      {segments.map(({ key, count, color }) => (
        <span key={key} style={{ flexGrow: count, background: color }} />
      ))}
    </div>
  );
}

export function PropertyList({
  summaries,
  forecastIds,
  hoveredId,
  onHover,
  onSelect,
}: {
  summaries: PropertySummary[];
  forecastIds: ReadonlySet<string>;
  hoveredId: string | null;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);

  const totals = useMemo(() => {
    const bySpecies = new Map<SpeciesKey, number>();
    let acres = 0, patches = 0, reports = 0;
    for (const s of summaries) {
      acres += acresOf(s);
      patches += s.patchCount;
      reports += s.reportCount;
      for (const [species, count] of Object.entries(recordsBySpecies(s)) as [SpeciesKey, number][]) {
        bySpecies.set(species, (bySpecies.get(species) ?? 0) + count);
      }
    }
    return { acres, patches, reports, bySpecies };
  }, [summaries]);

  const { visible, unrecorded } = useMemo(() => {
    const q = deferredQuery.trim().toLowerCase();
    const matching = q ? summaries.filter((s) => s.name.toLowerCase().includes(q)) : summaries.filter((s) => recordCount(s) > 0);
    return {
      visible: matching.toSorted(byStewardThenRecords),
      unrecorded: q ? 0 : summaries.length - matching.length,
    };
  }, [summaries, deferredQuery]);

  return (
    <div>
      <dl className="grid grid-cols-4 gap-3 border-y border-hairline py-4">
        {[
          { label: "Areas", value: formatNumber(summaries.length) },
          { label: "Acres", value: formatNumber(totals.acres) },
          { label: "Patches", value: formatNumber(totals.patches) },
          { label: "Reports", value: formatNumber(totals.reports) },
        ].map(({ label, value }) => (
          <div key={label} className="text-center">
            <dt className="eyebrow text-[0.62rem]">{label}</dt>
            <dd className="font-mono tabular mt-1 text-[1.35rem] leading-none tracking-[-0.03em]">{value}</dd>
          </div>
        ))}
      </dl>

      <ul className="mt-4 grid grid-cols-2 gap-x-4 gap-y-1.5" aria-label="Patches and reports by species">
        {TARGET_SPECIES.filter((s) => totals.bySpecies.get(s)).map((species) => (
          <li key={species} className="flex items-center gap-1.5 text-[0.75rem] text-fg-muted">
            <SpeciesDot species={species} className="size-2" />
            {speciesInfo(species).label}
            <span className="font-mono tabular text-fg-faint">{totals.bySpecies.get(species)}</span>
          </li>
        ))}
      </ul>

      <label className="relative mt-5 block">
        <span className="sr-only">Search conservation areas</span>
        <svg viewBox="0 0 20 20" className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-fg-faint" aria-hidden="true">
          <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <path d="m13 13 4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search conservation areas"
          className="h-10 w-full rounded-full border border-hairline bg-bg/40 pr-4 pl-10 text-[0.875rem] placeholder:text-fg-faint focus:border-hairline-strong focus:outline-none"
        />
      </label>

      <ul className="mt-3 -mx-2" onMouseLeave={() => onHover(null)}>
        {visible.map((s) => (
          <li key={s.id}>
            <button
              type="button"
              onClick={() => onSelect(s.id)}
              onMouseEnter={() => onHover(s.id)}
              onFocus={() => onHover(s.id)}
              className={`w-full rounded-2xl px-3 py-3 text-left transition-colors duration-200 ${
                hoveredId === s.id ? "bg-fg/[0.06]" : "hover:bg-fg/[0.04]"
              }`}
            >
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate text-[0.95rem] font-medium tracking-[-0.01em]">{s.name}</span>
                <span className="font-mono tabular shrink-0 text-[0.72rem] text-fg-faint">{formatAcreage(acresOf(s))}</span>
              </div>
              <div className="mt-2.5 flex items-center gap-3">
                <div className="flex-1">
                  <CompositionBar summary={s} />
                </div>
                <span className="font-mono tabular shrink-0 text-right text-[0.7rem] whitespace-nowrap text-fg-muted">
                  {recordCount(s)} reported
                </span>
              </div>
              {forecastIds.has(s.id) ? <span className="mt-2 block text-center text-[0.78rem] italic">Invasive forecast available</span> : null}
            </button>
          </li>
        ))}
        {visible.length === 0 ? <li className="px-3 py-6 text-sm text-fg-muted">No areas match “{query}”.</li> : null}
        {unrecorded ? (
          <li className="px-3 pt-3 pb-1 text-[0.75rem] text-fg-faint">
            {unrecorded} more {unrecorded === 1 ? "area has" : "areas have"} nothing recorded yet. Search to find them.
          </li>
        ) : null}
      </ul>
    </div>
  );
}
