"use client";

import Image from "next/image";
import { DecisionBadge } from "@/components/ui/DecisionBadge";
import { SpeciesDot } from "@/components/ui/Species";
import type { PatchFeature } from "@/lib/contracts";
import { OTHER_INVASIVE_NOTE, verdictOf } from "@/lib/decision";
import { patchPoint } from "@/lib/data/lexington";
import type { LoadedForecast } from "@/lib/forecast/source";
import { formatDate, formatLngLat } from "@/lib/format";
import { speciesInfo } from "@/lib/species";
import { REMOVAL_METHOD } from "@/lib/plan/removal";
import { SkipWhatIf, type SkipState } from "./SkipWhatIf";

const DECISION_COPY = {
  pull: "Safe to pull: the guarantee holds, so mistakenly pulled natives stay below α.",
  dont_pull: "Don’t pull: a native look-alike is likely. Leave it standing.",
  inspect: "Take a closer look: the guarantee doesn’t hold yet. Capture another view before pulling.",
} as const;


function optimizable(url: string) {
  if (url.startsWith("/")) return true;
  try {
    return ["inaturalist-open-data.s3.amazonaws.com", "static.inaturalist.org"].includes(new URL(url).hostname);
  } catch {
    return false;
  }
}

function SpecimenPlate({ species }: { species: string }) {
  const info = speciesInfo(species);
  return (
    <div className="relative grid aspect-[4/3] place-items-center overflow-hidden rounded-2xl border border-hairline bg-bg-sunken">
      <div
        aria-hidden="true"
        className="absolute size-40 rounded-full opacity-30 blur-2xl"
        style={{ background: info.color }}
      />
      <div className="relative text-center">
        <p className="font-display text-[1.35rem] italic">{info.scientific}</p>
        <p className="eyebrow mt-2 normal-case tracking-[0.04em]">No photo yet</p>
      </div>
    </div>
  );
}

export function PatchCard({
  patch,
  forecast,
  yearsAhead,
  skip,
  onToggleSkip,
}: {
  patch: PatchFeature;
  forecast: LoadedForecast | undefined;
  yearsAhead: number;
  skip: SkipState | null;
  onToggleSkip: () => void;
}) {
  const p = patch.properties;
  const info = speciesInfo(p.species);
  const verdict = verdictOf(p.decision);
  const photo = p.photos[0];
  const simulated = forecast?.meta.patches.some((f) => f.id === p.id) ?? false;
  const removal = forecast?.meta.per_patch_removal_method?.[p.id];
  const bySteward = p.decision.alpha == null;

  const facts: [string, React.ReactNode][] = [
    [
      "Source",
      p.source === "field" && bySteward
        ? "Identified in the field by a steward"
        : { field: "Field survey", inat: "iNaturalist", manual: "Manual entry" }[p.source],
    ],
    ...(removal ? [["Removal", REMOVAL_METHOD[removal].label] as [string, React.ReactNode]] : []),
  ];

  return (
    <article className="space-y-5">
      {photo ? (
        <figure>
          <div className="relative aspect-[4/3] overflow-hidden rounded-2xl bg-bg-sunken">
            <Image
              src={photo.url}
              alt={`${info.label} at the patch, ${formatDate(photo.taken_at)}`}
              fill
              sizes="400px"
              loading="eager"
              unoptimized={!optimizable(photo.url)}
              className="object-cover"
            />
          </div>
          <figcaption className="eyebrow mt-2 normal-case tracking-[0.04em]">{formatDate(photo.taken_at)}</figcaption>
        </figure>
      ) : (
        <SpecimenPlate species={p.species} />
      )}

      <div>
        <div className="flex items-center gap-2.5">
          <DecisionBadge action={verdict} />
          <span className="font-mono text-[0.7rem] text-fg-muted">
            {p.decision.alpha != null ? `α = ${p.decision.alpha}` : "decided by a steward"}
          </span>
        </div>
        <h2 className="font-display mt-3 flex items-center gap-3 text-[2rem] leading-[1.02] tracking-[-0.03em]">
          <SpeciesDot species={p.species} className="size-3" />
          {info.label}
        </h2>
        <p className="font-display mt-1 text-[1.05rem] text-fg-muted italic">{info.scientific}</p>
        {verdict === "other_invasive" || !bySteward ? (
          <p className="mt-3 text-[0.85rem] leading-relaxed text-fg-muted">
            {verdict === "other_invasive" ? OTHER_INVASIVE_NOTE : DECISION_COPY[p.decision.action]}
          </p>
        ) : null}
        {p.notes ? (
          <blockquote className="font-display mt-4 border-l-2 border-hairline-strong pl-4 text-[1.05rem] leading-snug italic">
            “{p.notes}”
          </blockquote>
        ) : null}
      </div>

      {simulated ? <SkipWhatIf state={skip} yearsAhead={yearsAhead} removal={removal} onToggle={onToggleSkip} /> : null}

      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-t border-hairline pt-5">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="eyebrow text-[0.6rem]">{label}</dt>
            <dd className="mt-1 text-[0.85rem]">{value}</dd>
          </div>
        ))}
      </dl>

      <p className="font-mono tabular border-t border-hairline pt-4 text-[0.7rem] text-fg-faint">
        {formatLngLat(patchPoint(patch))}
      </p>
    </article>
  );
}
