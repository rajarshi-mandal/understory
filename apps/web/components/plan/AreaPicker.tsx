"use client";

import { useState } from "react";
import { byStewardThenRecords, type PropertySummary } from "@/lib/data/lexington";

function AreaName({ name }: { name: string }) {
  const [first, ...rest] = name.split(" & ");
  return rest.length ? (
    <>
      {first} &amp;
      <br />
      {rest.join(" & ")}
    </>
  ) : (
    name
  );
}

export function AreaPicker({
  summaries,
  selected,
  onToggle,
}: {
  summaries: PropertySummary[];
  selected: readonly string[];
  onToggle: (id: string) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const areas = summaries
    .filter((s) => s.standingCount > 0 || selected.includes(s.id) || (showAll && s.reportCount > 0))
    .toSorted(byStewardThenRecords);
  const hidden = summaries.filter((s) => !s.standingCount && s.reportCount && !selected.includes(s.id)).length;

  return (
    <>
      <ul className="grid grid-cols-2 gap-1.5">
        {areas.map((s) => {
          const on = selected.includes(s.id);
          return (
            <li key={s.id}>
              <button
                type="button"
                aria-pressed={on}
                onClick={() => onToggle(s.id)}
                className={`flex h-full w-full flex-col items-center justify-center gap-0.5 rounded-2xl border px-3 py-2 text-center text-[0.8rem] leading-tight transition-colors duration-200 ${
                  on ? "border-fg bg-fg text-bg" : "border-hairline text-fg-muted hover:border-hairline-strong hover:text-fg"
                }`}
              >
                <AreaName name={s.name} />
                <span className={`font-mono text-[0.65rem] ${on ? "text-bg/70" : "text-fg-faint"}`}>
                  {s.standingCount ? `${s.standingCount} ${s.standingCount === 1 ? "patch" : "patches"}` : "no patches"}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {hidden > 0 || showAll ? (
        <button
          type="button"
          onClick={() => setShowAll((all) => !all)}
          className="mt-2.5 text-[0.75rem] text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg"
        >
          {showAll ? "Only areas with surveyed patches" : `Show ${hidden} more with iNaturalist reports`}
        </button>
      ) : null}
    </>
  );
}
