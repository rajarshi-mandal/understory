"use client";

import { Figures } from "@/components/ui/Figures";
import { SpeciesDot } from "@/components/ui/Species";
import type { PlanResponse } from "@/lib/contracts";
import type { PropertySummary, Visitable } from "@/lib/data/lexington";
import { formatM2, formatNumber } from "@/lib/format";
import { REMOVAL_METHOD } from "@/lib/plan/removal";
import { speciesInfo } from "@/lib/species";
import type { PlanDraft } from "./PlanForm";

const DAY_START_MIN = 9 * 60;
const clock = (minutes: number, dayStart = DAY_START_MIN) => {
  const total = dayStart + Math.round(minutes);
  const h = Math.floor(total / 60), m = total % 60;
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")}`;
};
const clockAm = (minutes: number, dayStart = DAY_START_MIN) =>
  `${clock(minutes, dayStart)} ${Math.floor((dayStart + Math.round(minutes)) / 60) % 24 < 12 ? "am" : "pm"}`;

export function PlanResults({
  plan,
  draft,
  visitables,
  summaries,
  focusGroupId,
  onFocusGroup,
  dayStartMin = DAY_START_MIN,
}: {
  plan: PlanResponse;
  draft: PlanDraft;
  visitables: ReadonlyMap<string, Visitable>;
  summaries: ReadonlyMap<string, PropertySummary>;
  focusGroupId: string | null;
  onFocusGroup: (id: string | null) => void;
  dayStartMin?: number;
}) {
  const { metrics } = plan;
  const tasks = new Map(plan.tasks.map((t) => [t.patch_id, t]));
  const itineraries = plan.routes
    .map((route, r) => ({ route, color: `var(--route-${(r % 6) + 1})` }))
    .toSorted((a, b) => Number(b.route.stops.length > 0) - Number(a.route.stops.length > 0));
  const splitAcrossProperties = new Set(Object.values(plan.volunteer_property_ids).filter(Boolean)).size > 1;
  const { day } = plan;
  const pile = day.sites.find((site) => site.loading_min > 0);

  return (
    <div className="space-y-7">
      <section>
        <p className="eyebrow">
          {draft.crew.length} {draft.crew.length === 1 ? "volunteer" : "volunteers"} in {day.groups}{" "}
          {day.groups === 1 ? "group" : "groups"}
        </p>
        <p className="font-mono tabular mt-4 text-[clamp(2.4rem,9vw,3.4rem)] leading-none tracking-[-0.05em]">
          <Figures>{formatNumber(metrics.prevented_m2_5yr)}</Figures>
          <span className="ml-1.5 text-[0.4em] tracking-normal text-fg-muted">m²</span>
        </p>
        <p className="mt-2 text-[0.9rem] leading-snug">of future spread prevented over five years</p>
      </section>

      <section className="border-t border-hairline pt-5">
        <div className="flex items-baseline justify-between">
          <p className="eyebrow">Itineraries (start {clockAm(0, dayStartMin)})</p>
          {focusGroupId ? (
            <button type="button" onClick={() => onFocusGroup(null)} className="text-[0.72rem] text-fg-muted hover:text-fg">
              Show everyone
            </button>
          ) : null}
        </div>
        <ol className="mt-4 space-y-4">
          {itineraries.map(({ route, color }) => {
            const focused = focusGroupId === route.group_id;
            const workplaceId = plan.volunteer_property_ids[route.members[0]?.volunteer_id ?? ""];
            const workplace = splitAcrossProperties && workplaceId ? summaries.get(workplaceId) : null;
            return (
              <li
                key={route.group_id}
                className={`rounded-2xl border p-4 transition-colors duration-300 ${
                  focused ? "border-hairline-strong bg-fg/[0.04]" : "border-hairline"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onFocusGroup(focused ? null : route.group_id)}
                  aria-pressed={focused}
                  disabled={!route.stops.length}
                  className="flex w-full items-center gap-2.5 text-left"
                >
                  <span className="size-2.5 shrink-0 rounded-full" style={{ background: color }} />
                  <span className="shrink-0 text-[0.95rem] font-medium">{route.group_name}</span>
                  <span className="min-w-0 truncate text-[0.8rem] text-fg-muted">
                    {route.members.map((m) => m.name).join(", ")}
                  </span>
                </button>
                {workplace ? <p className="mt-1 pl-5 text-[0.72rem] text-fg-faint">{workplace.name}</p> : null}
                {route.stops.length ? (
                  <ol className="mt-3 space-y-2.5 border-l border-hairline pl-4">
                    {route.stops.map((stop) => {
                      const task = tasks.get(stop.patch_id);
                      const target = visitables.get(stop.patch_id);
                      return (
                        <li key={stop.patch_id} className="grid grid-cols-[2.6rem_1fr] items-start gap-x-2 text-[0.8rem]">
                          <span className="font-mono tabular text-fg-muted">{clock(stop.arrive_min, dayStartMin)}</span>
                          <span className="min-w-0">
                            <span className="flex items-center gap-2">
                              <SpeciesDot species={stop.species} className="size-2" />
                              <span className="truncate">{speciesInfo(stop.species).label}</span>
                            </span>
                            {task && REMOVAL_METHOD[task.removal_method] ? (
                              <span className="block truncate pl-4 text-[0.7rem] text-fg-muted">{REMOVAL_METHOD[task.removal_method].label}</span>
                            ) : null}
                            <span className="block pl-4 text-[0.7rem] text-fg-faint">
                              prevents {formatNumber(stop.value_m2)} m²
                              {task?.area_source === "measured" ? ` · ${formatM2(task.area_m2)}` : ""}
                              {!target ? " · new from the field" : ""}
                            </span>
                          </span>
                        </li>
                      );
                    })}
                  </ol>
                ) : (
                  <p className="mt-3 text-[0.78rem] leading-relaxed text-fg-muted">
                    {plan.unassigned.some((u) => u.reason !== "not_selected")
                      ? "Nothing left that matches these skills and hours."
                      : "Free today: the other groups cover every patch. A good day to survey for new ones."}
                  </p>
                )}
              </li>
            );
          })}
        </ol>
        <div className="mt-6 text-[0.8rem] leading-relaxed">
          <p className="eyebrow">End of the day</p>
          <p className="mt-2.5">
            {pile
              ? `Everyone meets at the trailhead at ${clockAm(pile.last_return_min, dayStartMin)}, brings in the brush piles, and loads the dumpster together (${Math.max(1, Math.round(pile.loading_min))} min), done at ${clockAm(day.end_min, dayStartMin)}.`
              : `Everyone is back at the trailhead by ${clockAm(day.end_min, dayStartMin)}.`}
          </p>
        </div>
      </section>
    </div>
  );
}
