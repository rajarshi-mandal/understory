"use client";

import { AreaPicker } from "@/components/plan/AreaPicker";
import { SKILLS } from "@/components/plan/PlanForm";
import { planningNote, Spinner } from "@/components/ui/Pending";
import type { PropertySummary } from "@/lib/data/lexington";
import { useElapsedSeconds } from "@/lib/hooks/use-elapsed";
import type { Volunteer, WorkdayCreate } from "@/lib/live/types";
import { Avatar } from "./RosterTable";

export interface WorkdayDraft {
  title: string;
  date: string;
  startTime: string;
  hours: number;
  propertyIds: string[];
  crewIds: string[];
  leaderId: string | null;
  leaderOversees?: boolean;
}

export const OVERSEE_MIN_OTHERS = 8;

export function leaderCanOversee(draft: WorkdayDraft): boolean {
  const leaderId = draft.leaderId ?? draft.crewIds[0];
  return draft.crewIds.filter((id) => id !== leaderId).length >= OVERSEE_MIN_OTHERS;
}

export function toWorkdayCreate(draft: WorkdayDraft): WorkdayCreate {
  const leaderId = draft.leaderId ?? draft.crewIds[0];
  const oversees = leaderCanOversee(draft) && (draft.leaderOversees ?? true);
  const working = oversees ? draft.crewIds.filter((id) => id !== leaderId) : draft.crewIds;
  return {
    ...(draft.title.trim() ? { title: draft.title.trim() } : {}),
    date: draft.date,
    start_time: draft.startTime,
    property_ids: draft.propertyIds,
    leader_id: leaderId,
    volunteer_ids: working,
    minutes_available: Math.round(draft.hours * 60),
  };
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <fieldset className="border-t border-hairline pt-5">
      <legend className="sr-only">{label}</legend>
      <div className="flex items-baseline justify-between gap-3">
        <p className="eyebrow">{label}</p>
        {hint ? <p className="text-[0.72rem] text-fg-faint">{hint}</p> : null}
      </div>
      <div className="mt-3">{children}</div>
    </fieldset>
  );
}

const input =
  "mt-1 h-10 w-full rounded-xl border border-hairline bg-bg/40 px-3 font-mono text-[0.8rem] focus:border-hairline-strong focus:outline-none";

export function WorkdayForm({
  summaries,
  roster,
  draft,
  onChange,
  onSubmit,
  pending,
  error,
}: {
  summaries: PropertySummary[];
  roster: Volunteer[];
  draft: WorkdayDraft;
  onChange: (draft: WorkdayDraft) => void;
  onSubmit: () => void;
  pending: boolean;
  error: string | null;
}) {
  const seconds = useElapsedSeconds(pending);
  const people = roster.filter((v) => v.active);
  const leader = draft.leaderId && draft.crewIds.includes(draft.leaderId) ? draft.leaderId : null;
  const ready = draft.propertyIds.length > 0 && draft.crewIds.length > 0 && Boolean(draft.date);

  const toggleArea = (id: string) =>
    onChange({ ...draft, propertyIds: draft.propertyIds.includes(id) ? draft.propertyIds.filter((p) => p !== id) : [...draft.propertyIds, id] });

  const toggleMember = (id: string) => {
    const crewIds = draft.crewIds.includes(id) ? draft.crewIds.filter((c) => c !== id) : [...draft.crewIds, id];
    const leads = people.filter((v) => crewIds.includes(v.id) && v.role !== "steward").map((v) => v.id);
    const leaderId = draft.leaderId && crewIds.includes(draft.leaderId) ? draft.leaderId : (leads[0] ?? crewIds[0] ?? null);
    onChange({ ...draft, crewIds, leaderId });
  };

  return (
    <form
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !pending) onSubmit();
      }}
    >
      <Field label="Where" hint={`${draft.propertyIds.length} selected`}>
        <AreaPicker summaries={summaries} selected={draft.propertyIds} onToggle={toggleArea} />
      </Field>

      <Field label="When">
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className="text-[0.75rem] text-fg-muted">Date</span>
            <input type="date" required value={draft.date} onChange={(e) => onChange({ ...draft, date: e.target.value })} className={input} />
          </label>
          <label className="block">
            <span className="text-[0.75rem] text-fg-muted">Meet at the trailhead</span>
            <input type="time" required step={900} value={draft.startTime} onChange={(e) => onChange({ ...draft, startTime: e.target.value })} className={input} />
          </label>
        </div>
        <label className="mt-4 block">
          <span className="flex justify-between text-[0.75rem] text-fg-muted">
            Time on site <span className="font-mono text-fg">{draft.hours} h</span>
          </span>
          <input
            type="range"
            min={1}
            max={6}
            step={0.5}
            value={draft.hours}
            onChange={(e) => onChange({ ...draft, hours: Number(e.target.value) })}
            className="year-range mt-1.5 w-full"
            style={{ "--fill": `${((draft.hours - 1) / 5) * 100}%` } as React.CSSProperties}
          />
        </label>
      </Field>

      <Field label="Crew" hint={leader ? `led by ${roster.find((v) => v.id === leader)?.name}` : "pick who’s coming"}>
        {people.length ? (
          <ul className="space-y-1">
            {people.map((volunteer) => {
              const on = draft.crewIds.includes(volunteer.id);
              const leads = leader === volunteer.id;
              return (
                <li key={volunteer.id} className={`flex items-center gap-2.5 rounded-2xl px-2 py-1.5 transition-colors ${on ? "bg-fg/[0.05]" : ""}`}>
                  <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2.5">
                    <input type="checkbox" checked={on} onChange={() => toggleMember(volunteer.id)} className="size-4 accent-[var(--accent)]" />
                    <Avatar name={volunteer.name} color={volunteer.color} className={on ? "" : "opacity-50"} />
                    <span className="min-w-0">
                      <span className={`block truncate text-[0.85rem] ${on ? "font-medium" : "text-fg-muted"}`}>{volunteer.name}</span>
                      <span className="block truncate text-[0.68rem] text-fg-faint">
                        {volunteer.skills.map((s) => SKILLS.find((k) => k.key === s)?.label).join(", ") || "no skills yet"}
                      </span>
                    </span>
                  </label>
                  {on ? (
                    <button
                      type="button"
                      aria-pressed={leads}
                      onClick={() => onChange({ ...draft, leaderId: volunteer.id })}
                      title="Workday leader: watches the live view and gets the crew's messages"
                      className={`h-6 shrink-0 rounded-full border px-2 text-[0.65rem] transition-colors ${
                        leads ? "border-accent bg-accent/15 text-fg" : "border-hairline text-fg-faint hover:text-fg"
                      }`}
                    >
                      {leads ? "Leader" : "Make leader"}
                    </button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-[0.78rem] text-fg-faint">Add volunteers on the Roster tab first.</p>
        )}
        {leader && leaderCanOversee(draft) ? (
          <label className="mt-3 flex cursor-pointer items-start gap-2.5 px-2 text-[0.75rem] leading-snug text-fg-muted">
            <input
              type="checkbox"
              checked={draft.leaderOversees ?? true}
              onChange={(e) => onChange({ ...draft, leaderOversees: e.target.checked })}
              className="mt-0.5 size-4 accent-[var(--accent)]"
            />
            <span>
              {roster.find((v) => v.id === leader)?.name} oversees from the live view instead of working in a group
              <span className="block text-[0.68rem] text-fg-faint">
                The crew works in groups of two to five. With {OVERSEE_MIN_OTHERS} or more others, one person
                overseeing keeps the groups coordinated.
              </span>
            </span>
          </label>
        ) : leader && draft.crewIds.length > 1 ? (
          <p className="mt-3 px-2 text-[0.68rem] leading-snug text-fg-faint">
            {roster.find((v) => v.id === leader)?.name} works in a group too. Overseeing pays off from{" "}
            {OVERSEE_MIN_OTHERS} others up.
          </p>
        ) : null}
      </Field>

      <Field label="Name" hint="optional">
        <input
          value={draft.title}
          onChange={(e) => onChange({ ...draft, title: e.target.value })}
          placeholder="e.g. Saturday at Turning Mill Pond"
          maxLength={120}
          className="h-10 w-full rounded-xl border border-hairline bg-bg/40 px-3 text-[0.85rem] placeholder:text-fg-faint focus:border-hairline-strong focus:outline-none"
        />
      </Field>

      <div className="sticky bottom-0 -mx-5 border-t border-hairline bg-bg-raised/80 px-5 pt-4 pb-5 backdrop-blur-xl">
        <p className="text-[0.75rem] leading-relaxed text-fg-muted">
          {pending ? planningNote(seconds) : "The objective is to prevent the most spread of invasives over the next five years."}
        </p>
        {error ? <p className="mt-2 text-[0.8rem] text-lanternfly">{error}</p> : null}
        <button
          type="submit"
          disabled={!ready || pending}
          className={`mt-3 flex h-12 w-full items-center justify-between rounded-full bg-fg pr-2 pl-6 text-[0.95rem] font-medium text-bg transition-[transform,opacity] hover:scale-[1.01] active:scale-[0.99] disabled:hover:scale-100 ${pending ? "cursor-wait" : "disabled:opacity-40"}`}
        >
          {pending ? "Planning…" : "Plan the workday"}
          <span className="grid size-8 place-items-center rounded-full bg-bg/15">
            {pending ? <Spinner tone="bg" /> : "→"}
          </span>
        </button>
      </div>
    </form>
  );
}
