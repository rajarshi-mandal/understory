"use client";

import Link from "next/link";
import { ArrowRight } from "@/components/ui/Arrow";
import { useState } from "react";
import { DecisionBadge } from "@/components/ui/DecisionBadge";
import { Figures } from "@/components/ui/Figures";
import { SpeciesDot, STATUS_META, STATUS_ORDER } from "@/components/ui/Species";
import type { OccurrenceFeature, PatchFeature } from "@/lib/contracts";
import { footprintM2 } from "@/lib/data/footprint";
import { acresOf } from "@/lib/data/official-acres";
import { verdictOf } from "@/lib/decision";
import { isStanding, recordsBySpecies, type PropertySummary } from "@/lib/data/lexington";
import { expectedAt } from "@/lib/forecast/raster";
import { FORECAST_BASE_YEAR } from "@/lib/forecast/settings";
import type { LoadedForecast } from "@/lib/forecast/source";
import { formatAcreage, formatDate, formatM2, formatNumber } from "@/lib/format";
import { speciesInfo, type SpeciesKey } from "@/lib/species";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-hairline pt-5">
      <h3 className="eyebrow">{title}</h3>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function SpeciesBars({ counts }: { counts: [SpeciesKey, number, string][] }) {
  const max = Math.max(1, ...counts.map(([, n]) => n));
  return (
    <ul className="space-y-3.5">
      {counts.map(([key, count, note]) => (
        <li key={key} className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 text-[0.82rem]">
          <span className="flex items-center gap-2">
            <SpeciesDot species={key} />
            {speciesInfo(key).label}
          </span>
          <span className="font-mono tabular text-[0.72rem] text-fg-muted">{note}</span>
          <span className="col-span-2 h-1 overflow-hidden rounded-full bg-hairline">
            <span className="block h-full rounded-full" style={{ width: `${(count / max) * 100}%`, background: speciesInfo(key).color }} />
          </span>
        </li>
      ))}
    </ul>
  );
}

const REPORTS_SHOWN = 8;
const PATCHES_SHOWN = 5;

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function recordsSentence(summary: PropertySummary) {
  const kinds = [
    summary.patchCount ? `${count(summary.patchCount, "patch", "patches")} surveyed in person by the lead steward` : null,
    summary.reportCount ? count(summary.reportCount, "iNaturalist report", "iNaturalist reports") : null,
  ].filter(Boolean);
  const records = kinds.length ? `${kinds.join(" and ")}.` : "No records yet.";
  return summary.lastVisit ? `${records} Last survey conducted on ${formatDate(summary.lastVisit)}.` : records;
}

export function PropertyDetail({
  summary,
  patches,
  reports,
  forecast,
  yearsAhead,
  onSelectPatch,
  onSelectReport,
}: {
  summary: PropertySummary;
  patches: PatchFeature[] | null;
  reports: OccurrenceFeature[] | null;
  forecast: LoadedForecast | undefined;
  yearsAhead: number;
  onSelectPatch: (id: string) => void;
  onSelectReport: (id: string) => void;
}) {
  const [allReports, setAllReports] = useState(false);
  const [allPatches, setAllPatches] = useState(false);
  const raster = forecast?.meta.patches.length ? forecast.raster : undefined;
  const seedShadow = forecast?.meta.per_patch_seed_shadow_m2;
  const horizon = yearsAhead > 0 ? yearsAhead : (raster?.horizons.at(-1) ?? 5);
  const expected = raster ? expectedAt(raster, horizon) : null;

  const pressure = (Object.entries(recordsBySpecies(summary)) as [SpeciesKey, number][])
    .sort((a, b) => b[1] - a[1])
    .map(([key, total]): [SpeciesKey, number, string] => {
      const surveyed = summary.bySpecies[key] ?? 0;
      const reported = summary.reportsBySpecies[key] ?? 0;
      return [key, total, [surveyed && `${surveyed} surveyed`, reported && `${reported} reported`].filter(Boolean).join(" & ")];
    });

  const ranked = patches?.toSorted((a, b) => {
    const shadow = (p: PatchFeature) => seedShadow?.[p.properties.id] ?? -1;
    return (
      shadow(b) - shadow(a) ||
      Number(isStanding(b.properties.status)) - Number(isStanding(a.properties.status)) ||
      footprintM2(b.properties.species, b.properties.area_m2) - footprintM2(a.properties.species, a.properties.area_m2)
    );
  });
  const recentReports = reports?.toSorted((a, b) => (b.properties.observed_on ?? "").localeCompare(a.properties.observed_on ?? ""));

  return (
    <div className="space-y-6">
      <div>
        <p className="eyebrow">
          {summary.town} conservation land, {formatAcreage(acresOf(summary))}
        </p>
        <h2 className="font-display mt-2 text-[2.2rem] leading-[1] tracking-[-0.03em] text-balance">{summary.name}</h2>
        <p className="mt-3 text-[0.85rem] leading-relaxed text-fg-muted">{recordsSentence(summary)}</p>
      </div>

      {pressure.length ? (
        <Section title="Invasive pressure">
          <SpeciesBars counts={pressure} />
        </Section>
      ) : null}

      {forecast && raster && expected ? (
        <Section title={`Forecast for ${Math.round(FORECAST_BASE_YEAR + horizon)}`}>
          <p className="font-mono tabular text-[1.6rem] leading-none tracking-[-0.03em]"><Figures>{formatM2(expected.expected_m2)}</Figures></p>
          <p className="mt-1.5 text-[0.78rem] leading-relaxed text-fg-muted">
            expected invaded area if nobody acts. The 90% confidence interval is from {formatNumber(expected.ci90_m2[0])}{" "}
            to {formatNumber(expected.ci90_m2[1])} m².
          </p>
        </Section>
      ) : forecast ? (
        <Section title="Forecast">
          <p className="text-[0.8rem] leading-relaxed text-fg-muted">
            Nothing to simulate yet. Forecasts spread from the patches stewards survey in the field; iNaturalist reports
            are leads until someone confirms them.
          </p>
        </Section>
      ) : null}

      {summary.patchCount ? (
        <Section title="Patch status">
          <div className="flex h-2 gap-px overflow-hidden rounded-full">
            {STATUS_ORDER.map((status) => (
              <span key={status} style={{ flexGrow: summary.byStatus[status], background: STATUS_META[status].color }} />
            ))}
          </div>
          <ul className="mt-3 grid grid-cols-2 gap-1.5 text-[0.78rem] text-fg-muted">
            {STATUS_ORDER.map((status) => (
              <li key={status} className="flex items-center gap-2">
                <span className="size-1.5 rounded-full" style={{ background: STATUS_META[status].color }} />
                {STATUS_META[status].label}
                <span className="font-mono tabular ml-auto pr-4 text-fg-faint">{summary.byStatus[status]}</span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <Section title="Impactful patches">
        {!ranked ? (
          <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading</p>
        ) : ranked.length ? (
          <ul className="-mx-2">
            {(allPatches ? ranked : ranked.slice(0, PATCHES_SHOWN)).map(({ properties: p }) => (
              <li key={p.id}>
                <button
                  type="button"
                  onClick={() => onSelectPatch(p.id)}
                  className="grid w-full grid-cols-[auto_1fr_auto] items-center gap-x-3 rounded-xl px-2 py-2.5 text-left transition-colors hover:bg-fg/[0.05]"
                >
                  <SpeciesDot species={p.species} />
                  <span className="truncate text-[0.85rem]">
                    {speciesInfo(p.species).label}{" "}
                    <span className="font-mono tabular text-[0.68rem] text-fg-faint">
                      (
                      {seedShadow?.[p.id] != null
                        ? `clearing prevents ${formatNumber(seedShadow[p.id])} m²`
                        : p.area_m2 != null
                          ? formatM2(p.area_m2)
                          : "unmeasured"}
                      )
                    </span>
                  </span>
                  {p.decision.action !== "pull" ? <DecisionBadge action={verdictOf(p.decision)} className="h-5 px-2 text-[0.58rem]" /> : <span />}
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[0.8rem] leading-relaxed text-fg-muted">
            No surveyed patches yet. Stewards add them from the field with Understory Field.
          </p>
        )}
        {ranked && ranked.length > PATCHES_SHOWN ? (
          <button
            type="button"
            onClick={() => setAllPatches((all) => !all)}
            className="mt-1 text-[0.75rem] text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg"
          >
            {allPatches ? "Show fewer" : `Show all ${ranked.length}`}
          </button>
        ) : null}
      </Section>

      {recentReports?.length ? (
        <Section title="iNaturalist reports">
          <ul className="-mx-2">
            {(allReports ? recentReports : recentReports.slice(0, REPORTS_SHOWN)).map(({ properties: r }) => (
              <li key={r.id}>
                <button
                  type="button"
                  onClick={() => onSelectReport(r.id)}
                  className="grid w-full grid-cols-[auto_1fr_auto] items-center gap-x-3 rounded-xl px-2 py-2 text-left transition-colors hover:bg-fg/[0.05]"
                >
                  <SpeciesDot species={r.species ?? ""} className="size-2" />
                  <span className="truncate text-[0.82rem]">{speciesInfo(r.species ?? "").label}</span>
                  <span className="font-mono tabular text-[0.7rem] text-fg-faint">
                    {r.observed_on ? formatDate(r.observed_on) : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {recentReports.length > REPORTS_SHOWN ? (
            <button
              type="button"
              onClick={() => setAllReports((all) => !all)}
              className="mt-1 text-[0.75rem] text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg"
            >
              {allReports ? "Show fewer" : `Show all ${recentReports.length}`}
            </button>
          ) : null}
        </Section>
      ) : null}

      <Link
        href={`/planner?property=${summary.id}`}
        className="flex h-11 items-center justify-between rounded-full bg-fg px-5 text-[0.9rem] font-medium text-bg transition-transform hover:scale-[1.01] active:scale-[0.99]"
      >
        Plan a workday here <ArrowRight className="size-4" />
      </Link>
    </div>
  );
}
