"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { SpeciesDot } from "@/components/ui/Species";
import { formatNumber } from "@/lib/format";
import { clockAfter, crewOf, roughClockAfter, routeGroupId, routeMembers } from "@/lib/live/format";
import type { WorkdayDetail } from "@/lib/live/types";
import { speciesInfo } from "@/lib/species";

const spring = { type: "spring", duration: 0.6, bounce: 0.12 } as const;

export function Assignments({
  workday,
  focusGroupId,
  onFocusGroup,
}: {
  workday: WorkdayDetail;
  focusGroupId: string | null;
  onFocusGroup: (id: string | null) => void;
}) {
  const crew = crewOf(workday);
  const people = new Map(crew.map((c) => [c.id, c]));
  const routes = workday.plan?.routes ?? [];
  const inGroups = new Set(routes.flatMap((r) => routeMembers(r).map((m) => m.volunteer_id)));
  const outside = crew.filter((c) => !inGroups.has(c.id));
  const pile = workday.plan?.day?.sites.find((site) => site.loading_min > 0);
  const metrics = workday.plan?.metrics;
  const seen = crew.filter((c) => c.assignment_seen_at).length;

  return (
    <div className="space-y-6">
      {workday.join_code ? (
        <section className="rounded-[1.4rem] border border-hairline-strong bg-bg-raised/50 p-4 text-center">
          <p className="eyebrow">Join code</p>
          <motion.p
            initial={{ opacity: 0, scale: 0.94, filter: "blur(6px)" }}
            animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
            transition={spring}
            className="font-mono tabular mt-2 text-[2.6rem] leading-none tracking-[0.08em]"
          >
            {workday.join_code.slice(0, 3)}
            <span className="ml-[0.18em]">{workday.join_code.slice(3)}</span>
          </motion.p>
          <p className="mt-2.5 text-[0.75rem] leading-relaxed text-fg-muted">
            Each phone already has its group’s assignment. The crew can check tasks off, share their location, and message the
            leader through the mobile app.
          </p>
          <p className="mt-2 font-mono text-[0.65rem] text-fg-faint">
            {seen}/{crew.length} phones have opened their assignment
          </p>
        </section>
      ) : null}

      {metrics ? (
        <p className="text-[0.78rem] leading-relaxed text-fg-muted">
          Prevents <span className="font-mono tabular text-fg">{formatNumber(metrics.prevented_m2_5yr)}</span> m² over five years
        </p>
      ) : null}

      <section>
        <div className="flex items-baseline justify-between">
          <p className="eyebrow">Assignments</p>
          {focusGroupId ? (
            <button type="button" onClick={() => onFocusGroup(null)} className="text-[0.72rem] text-fg-muted hover:text-fg">
              Show everyone
            </button>
          ) : null}
        </div>
        <ol className="mt-3 space-y-3">
          {routes.map((route, i) => {
            const groupId = routeGroupId(route);
            const members = routeMembers(route).map((m) => people.get(m.volunteer_id)).filter((m) => m !== undefined);
            const focused = focusGroupId === groupId;
            const color = members[0]?.color ?? "var(--route-1)";
            return (
              <motion.li
                key={groupId}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ ...spring, delay: 0.05 * i }}
                className={`rounded-2xl border p-3.5 transition-colors ${focused ? "border-hairline-strong bg-fg/[0.04]" : "border-hairline"}`}
              >
                <button
                  type="button"
                  onClick={() => onFocusGroup(focused ? null : groupId)}
                  disabled={!route.stops.length}
                  aria-pressed={focused}
                  className="flex w-full items-center gap-2.5 text-left"
                >
                  <span className="size-2.5 shrink-0 rounded-full" style={{ background: color }} />
                  <span className="text-[0.92rem] font-medium">{route.group_name ?? members[0]?.name}</span>
                  <span className="ml-auto font-mono text-[0.65rem] text-fg-faint">
                    {members.length} {members.length === 1 ? "person" : "together"}
                  </span>
                </button>
                <p className="mt-1.5 pl-5 text-[0.75rem] text-fg-muted">{members.map((member) => member.name).join(", ")}</p>
                {route.stops.length ? (
                  <>
                    <ol className="mt-3 space-y-2 border-l border-hairline pl-4">
                      {route.stops.map((stop) => (
                        <li key={stop.patch_id} className="grid grid-cols-[2.6rem_1fr_auto] items-center gap-x-2 text-[0.78rem]">
                          <span className="font-mono tabular text-fg-muted">{clockAfter(workday.starts_at, stop.arrive_min)}</span>
                          <span className="flex min-w-0 items-center gap-2">
                            <SpeciesDot species={stop.species} className="size-2" />
                            <span className="truncate">
                              {speciesInfo(stop.species).label}
                              {(stop.patch_ids?.length ?? 1) > 1 ? ` ×${stop.patch_ids?.length}` : ""}
                            </span>
                          </span>
                          <span className="font-mono tabular text-[0.68rem] text-fg-muted">{stop.work_min} min</span>
                        </li>
                      ))}
                    </ol>
                    <p className="mt-2.5 pl-4 font-mono text-[0.64rem] text-fg-faint">
                      back at the trailhead {clockAfter(workday.starts_at, route.return_min)} ({formatNumber(route.totals.walk_m)} m on foot)
                    </p>
                  </>
                ) : (
                  <p className="mt-2.5 text-[0.75rem] leading-relaxed text-fg-muted">No stops today: surveying the trails together.</p>
                )}
              </motion.li>
            );
          })}
        </ol>
        {outside.length || pile ? (
          <p className="mt-3 text-[0.75rem] leading-relaxed text-fg-muted">
            {outside
              .map((member) => `${member.name} ${member.id === workday.leader_id ? "leads from the live view." : "is in no group today."}`)
              .join(" ")}
            {pile
              ? ` Everyone meets at the trailhead at ${clockAfter(workday.starts_at, pile.last_return_min)} to bring in the brush piles and load the dumpster together. Planned to finish at around ${roughClockAfter(workday.starts_at, pile.end_min)}.`
              : ""}
          </p>
        ) : null}
      </section>

      {workday.status !== "done" ? (
        <Link
          href={`/live?workday=${workday.id}`}
          className="flex h-12 items-center justify-between rounded-full bg-fg pr-2 pl-6 text-[0.95rem] font-medium text-bg transition-transform hover:scale-[1.01] active:scale-[0.99]"
        >
          {workday.status === "live" ? "Watch it live" : "Open the live view"}
          <span className="grid size-8 place-items-center rounded-full bg-bg/15">→</span>
        </Link>
      ) : null}
    </div>
  );
}
