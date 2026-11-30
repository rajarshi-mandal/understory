"use client";

import { planningNote, Spinner } from "@/components/ui/Pending";
import type { DataSource } from "@/lib/api/status";
import type { PlanRequest, VolunteerSkill } from "@/lib/contracts";
import type { PropertySummary } from "@/lib/data/lexington";
import { useElapsedSeconds } from "@/lib/hooks/use-elapsed";
import { PLAN_PRESETS, planKey, ROSTER } from "@/lib/plan/presets";
import { AreaPicker } from "./AreaPicker";

export interface CrewMember {
  id: string;
  name: string;
  skills: VolunteerSkill[];
}

export interface PlanDraft {
  propertyIds: string[];
  date: string;
  hours: number;
  crew: CrewMember[];
}

export const SKILLS: { key: VolunteerSkill; label: string }[] = [
  { key: "hand_pull", label: "Hand-pull" },
  { key: "cut", label: "Cut" },
  { key: "herbicide_licensed", label: "Herbicide" },
];

const MAX_CREW = ROSTER.length;

export function toPlanRequest(draft: PlanDraft): PlanRequest {
  return {
    property_ids: draft.propertyIds,
    date: draft.date,
    volunteers: draft.crew.map((m, i) => ({ id: m.id, name: m.name.trim() || `Volunteer ${i + 1}`, skills: m.skills })),
    minutes_available: Math.round(draft.hours * 60),
    objective: "prevented_spread",
  };
}

export function fromPlanRequest(request: PlanRequest): PlanDraft {
  return {
    propertyIds: request.property_ids,
    date: request.date,
    hours: request.minutes_available / 60,
    crew: request.volunteers.map(({ id, name, skills }) => ({ id, name, skills })),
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

function Range({
  label,
  value,
  unit = "",
  min,
  max,
  step,
  onChange,
}: {
  label: string;
  value: number;
  unit?: string;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
}) {
  return (
    <label className="block">
      <span className="flex justify-between text-[0.75rem] text-fg-muted">
        {label}
        <span className="font-mono text-fg">
          {value}
          {unit}
        </span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="year-range mt-1.5 w-full"
        style={{ "--fill": `${((Math.max(min, value) - min) / (max - min)) * 100}%` } as React.CSSProperties}
      />
    </label>
  );
}

export function PlanForm({
  summaries,
  draft,
  onChange,
  onSubmit,
  pending,
  error,
  mode,
  bakedKeys,
}: {
  summaries: PropertySummary[];
  draft: PlanDraft;
  onChange: (draft: PlanDraft) => void;
  onSubmit: () => void;
  pending: boolean;
  error: string | null;
  mode: DataSource | null;
  bakedKeys: ReadonlySet<string>;
}) {
  const seconds = useElapsedSeconds(pending && mode !== "baked");
  const key = planKey(toPlanRequest(draft));
  const precomputed = bakedKeys.has(key);

  const toggleArea = (id: string) =>
    onChange({
      ...draft,
      propertyIds: draft.propertyIds.includes(id) ? draft.propertyIds.filter((p) => p !== id) : [...draft.propertyIds, id],
    });

  const updateMember = (id: string, patch: Partial<CrewMember>) =>
    onChange({ ...draft, crew: draft.crew.map((m) => (m.id === id ? { ...m, ...patch } : m)) });

  const resizeCrew = (size: number) => {
    if (size <= draft.crew.length) return onChange({ ...draft, crew: draft.crew.slice(0, size) });
    const taken = new Set(draft.crew.map((m) => m.id));
    const added = ROSTER.filter((v) => !taken.has(v.id)).slice(0, size - draft.crew.length);
    onChange({ ...draft, crew: [...draft.crew, ...added.map(({ id, name, skills }) => ({ id, name, skills: [...skills] }))] });
  };

  const addMember = () => {
    const next = Math.max(0, ...draft.crew.map((m) => Number(m.id.replace(/\D/g, "")) || 0)) + 1;
    onChange({ ...draft, crew: [...draft.crew, { id: `v${next}`, name: "", skills: ["hand_pull"] }] });
  };

  const complete = draft.propertyIds.length > 0 && draft.crew.length > 0 && draft.crew.every((m) => m.skills.length > 0);
  const ready = complete && (mode !== "baked" || precomputed);

  return (
    <form
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !pending) onSubmit();
      }}
    >
      {mode === "baked" ? (
        <Field label="Precomputed plans">
          <ul className="grid grid-cols-2 gap-1.5">
            {PLAN_PRESETS.map((preset) => {
              const on = planKey(preset.request) === key;
              return (
                <li key={preset.id}>
                  <button
                    type="button"
                    aria-pressed={on}
                    onClick={() => onChange(fromPlanRequest(preset.request))}
                    className={`w-full rounded-2xl border px-3 py-2 text-left transition-colors duration-200 ${
                      on ? "border-fg bg-fg text-bg" : "border-hairline hover:border-hairline-strong"
                    }`}
                  >
                    <span className="block text-[0.82rem] font-medium">{preset.label}</span>
                    <span className={`block truncate text-[0.68rem] ${on ? "text-bg/70" : "text-fg-faint"}`}>{preset.detail}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </Field>
      ) : (
        <Field label="Crew">
          <div className="grid grid-cols-2 gap-5">
            <Range label="People" value={draft.crew.length} min={1} max={MAX_CREW} step={1} onChange={resizeCrew} />
            <Range
              label="Hours"
              value={draft.hours}
              unit=" h"
              min={1}
              max={6}
              step={0.5}
              onChange={(hours) => onChange({ ...draft, hours })}
            />
          </div>
        </Field>
      )}

      <Field label="Where" hint={`${draft.propertyIds.length} selected`}>
        <AreaPicker summaries={summaries} selected={draft.propertyIds} onToggle={toggleArea} />
      </Field>

      <Field label="When">
        <input
          type="date"
          value={draft.date}
          min="2026-10-12"
          onChange={(event) => onChange({ ...draft, date: event.target.value })}
          aria-label="Date"
          className="h-10 w-full rounded-xl border border-hairline bg-bg/40 px-3 font-mono text-[0.8rem] focus:border-hairline-strong focus:outline-none"
          required
        />
      </Field>

      <Field label="Volunteers" hint="† licensed applicators only">
        <ul className="space-y-2.5">
          {draft.crew.map((member, i) => (
            <li key={member.id} className="rounded-2xl border border-hairline p-2.5">
              <div className="flex items-center gap-2.5 pl-1">
                <input
                  value={member.name}
                  onChange={(event) => updateMember(member.id, { name: event.target.value })}
                  placeholder={`Volunteer ${i + 1}`}
                  aria-label={`Volunteer ${i + 1} name`}
                  className="h-8 min-w-0 flex-1 bg-transparent text-[0.9rem] placeholder:text-fg-faint focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => onChange({ ...draft, crew: draft.crew.filter((m) => m.id !== member.id) })}
                  aria-label={`Remove ${member.name || `volunteer ${i + 1}`}`}
                  className="grid size-7 place-items-center rounded-full text-fg-faint transition-colors hover:bg-fg/[0.06] hover:text-fg"
                >
                  ×
                </button>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5 pl-1">
                {SKILLS.map(({ key, label }) => {
                  const on = member.skills.includes(key);
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={on}
                      onClick={() =>
                        updateMember(member.id, {
                          skills: on ? member.skills.filter((s) => s !== key) : [...member.skills, key],
                        })
                      }
                      className={`h-7 rounded-full border px-2.5 text-[0.72rem] transition-colors duration-200 ${
                        on ? "border-accent bg-accent/15 text-fg" : "border-hairline text-fg-faint hover:text-fg"
                      }`}
                    >
                      {label}
                      {key === "herbicide_licensed" ? "†" : ""}
                    </button>
                  );
                })}
              </div>
            </li>
          ))}
        </ul>
        {draft.crew.length < MAX_CREW ? (
          <button
            type="button"
            onClick={addMember}
            className="mt-2.5 flex h-9 w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-hairline-strong text-[0.8rem] text-fg-muted transition-colors hover:text-fg"
          >
            + Add volunteer
          </button>
        ) : null}
      </Field>

      <div className="sticky bottom-0 -mx-5 border-t border-hairline bg-bg-raised/80 px-5 pt-4 pb-5 backdrop-blur-xl">
        {mode === "baked" ? (
          <p className="text-[0.75rem] leading-relaxed text-fg-muted">
            {precomputed
              ? "The live planner isn’t running here, so this shows the plan it made in advance for this crew."
              : "The live planner isn’t running here. Pick one of the plans it made in advance above."}
          </p>
        ) : (
          <p className="text-[0.75rem] leading-relaxed text-fg-muted">
            {pending ? planningNote(seconds) : "The objective is to prevent the most spread of invasives over the next five years."}
          </p>
        )}
        {error ? <p className="mt-2 text-[0.8rem] text-lanternfly">{error}</p> : null}
        <button
          type="submit"
          disabled={!ready || pending || mode === null}
          className={`mt-3 flex h-12 w-full items-center justify-between rounded-full bg-fg pr-2 pl-6 text-[0.95rem] font-medium text-bg transition-[transform,opacity] hover:scale-[1.01] active:scale-[0.99] disabled:hover:scale-100 ${pending ? "cursor-wait" : "disabled:opacity-40"}`}
        >
          {pending ? "Planning…" : mode === "baked" ? "Show the precomputed plan" : "Plan the workday"}
          <span className="grid size-8 place-items-center rounded-full bg-bg/15">
            {pending ? <Spinner tone="bg" /> : "→"}
          </span>
        </button>
      </div>
    </form>
  );
}
