"use client";

import { SpeciesDot } from "@/components/ui/Species";
import type { OccurrenceFeature } from "@/lib/contracts";
import { formatDate, formatLngLat } from "@/lib/format";
import { speciesInfo } from "@/lib/species";

export function ReportCard({ report, propertyName }: { report: OccurrenceFeature; propertyName: string | null }) {
  const r = report.properties;
  const info = speciesInfo(r.species ?? "");
  const [lng, lat] = report.geometry.coordinates;

  return (
    <article className="space-y-5">
      <div className="relative grid aspect-[16/9] place-items-center overflow-hidden rounded-2xl border border-hairline bg-bg-sunken">
        <div aria-hidden="true" className="absolute size-44 rounded-full opacity-25 blur-2xl" style={{ background: info.color }} />
        <div className="relative text-center">
          <p className="eyebrow">Community report</p>
          <p className="font-display mt-2 text-[1.3rem] italic">{r.taxon_name ?? info.scientific}</p>
        </div>
      </div>

      <div>
        {r.observed_on ? <p className="eyebrow normal-case tracking-[0.04em]">{formatDate(r.observed_on)}</p> : null}
        <h2 className="font-display mt-3 flex items-center gap-3 text-[2rem] leading-[1.02] tracking-[-0.03em]">
          <SpeciesDot species={r.species ?? ""} className="size-3" />
          {info.label}
        </h2>
        <p className="mt-3 text-[0.85rem] leading-relaxed text-fg-muted">
          Reported {propertyName ? `in ${propertyName}` : "near Lexington’s conservation land"} in iNaturalist but not yet
          surveyed. A steward can confirm it with Understory Field, or a workday can include it.
        </p>
      </div>

      {r.url ? (
        <a
          href={r.url}
          target="_blank"
          rel="noopener noreferrer"
          className="flex h-11 items-center justify-between rounded-full border border-hairline-strong px-5 text-[0.88rem] transition-colors hover:bg-fg/[0.05]"
        >
          View the observation on iNaturalist <span aria-hidden="true">↗</span>
        </a>
      ) : null}

      <p className="font-mono tabular border-t border-hairline pt-4 text-[0.7rem] text-fg-faint">
        {formatLngLat([lng, lat])}
      </p>
    </article>
  );
}
