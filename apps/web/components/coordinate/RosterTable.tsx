"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { SKILLS } from "@/components/plan/PlanForm";
import { Switch } from "@/components/ui/Switch";
import type { VolunteerSkill } from "@/lib/contracts";
import { volunteerId } from "@/lib/live/client";
import type { Role, Volunteer } from "@/lib/live/types";

const ROLES: { key: Role; label: string }[] = [
  { key: "steward", label: "Steward" },
  { key: "lead", label: "Lead Steward" },
  { key: "coordinator", label: "Coordinator" },
];
const SHORT: Record<VolunteerSkill, string> = { hand_pull: "Pull", cut: "Cut", herbicide_licensed: "Herbicide" };
const spring = { type: "spring", duration: 0.35, bounce: 0.1 } as const;

export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");
}

export function Avatar({ name, color, className }: { name: string; color: string; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`grid size-7 shrink-0 place-items-center rounded-full text-[0.62rem] font-semibold tracking-[0.02em] text-white ${className ?? ""}`}
      style={{ background: color }}
    >
      {initials(name)}
    </span>
  );
}

type Editing = { id: string | null; name: string; role: Role; skills: VolunteerSkill[]; active: boolean };

export function RosterTable({
  roster,
  onSave,
}: {
  roster: Volunteer[];
  onSave: (id: string, volunteer: Omit<Volunteer, "id" | "color">) => Promise<void>;
}) {
  const [editing, setEditing] = useState<Editing | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = roster.filter((v) => v.active).length;

  const start = (volunteer: Volunteer | null) => {
    setError(null);
    setEditing(
      volunteer
        ? { id: volunteer.id, name: volunteer.name, role: volunteer.role, skills: volunteer.skills, active: volunteer.active }
        : { id: null, name: "", role: "steward", skills: ["hand_pull"], active: true },
    );
  };

  const save = async () => {
    if (!editing || !editing.name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const id = editing.id ?? volunteerId(editing.name, new Set(roster.map((v) => v.id)));
      await onSave(id, { name: editing.name.trim(), role: editing.role, skills: editing.skills, active: editing.active });
      setEditing(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const editor = editing ? (
    <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} transition={spring} className="overflow-hidden">
      <form
        className="mt-1 mb-2 space-y-3 rounded-2xl border border-hairline-strong bg-bg-raised/60 p-3"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <input
          autoFocus
          value={editing.name}
          onChange={(e) => setEditing({ ...editing, name: e.target.value })}
          placeholder="Name"
          aria-label="Name"
          className="h-9 w-full rounded-xl border border-hairline bg-bg/40 px-3 text-[0.88rem] placeholder:text-fg-faint focus:border-hairline-strong focus:outline-none"
        />
        <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Role">
          {ROLES.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              role="radio"
              aria-checked={editing.role === key}
              onClick={() => setEditing({ ...editing, role: key })}
              className={`h-7 rounded-full border px-2.5 text-[0.72rem] transition-colors ${
                editing.role === key ? "border-fg bg-fg text-bg" : "border-hairline text-fg-muted hover:text-fg"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-1.5" aria-label="Skills">
          {SKILLS.map(({ key, label }) => {
            const on = editing.skills.includes(key);
            return (
              <button
                key={key}
                type="button"
                aria-pressed={on}
                onClick={() => setEditing({ ...editing, skills: on ? editing.skills.filter((s) => s !== key) : [...editing.skills, key] })}
                className={`h-7 rounded-full border px-2.5 text-[0.72rem] transition-colors ${
                  on ? "border-accent bg-accent/15 text-fg" : "border-hairline text-fg-faint hover:text-fg"
                }`}
              >
                {label}
                {key === "herbicide_licensed" ? "†" : ""}
              </button>
            );
          })}
        </div>
        <div className="flex items-center justify-between gap-3">
          <label className="flex items-center gap-2.5 text-[0.75rem] text-fg-muted">
            <Switch checked={editing.active} onChange={(on) => setEditing({ ...editing, active: on })} label="Active" />
            {editing.active ? "Active" : "Inactive: not offered for workdays"}
          </label>
          <div className="flex gap-1.5">
            <button type="button" onClick={() => setEditing(null)} className="h-8 rounded-full px-3 text-[0.75rem] text-fg-muted hover:text-fg">
              Cancel
            </button>
            <button type="submit" disabled={saving || !editing.name.trim()} className="h-8 rounded-full bg-fg px-3.5 text-[0.75rem] font-medium text-bg disabled:opacity-40">
              {saving ? "Saving…" : editing.id ? "Save" : "Add"}
            </button>
          </div>
        </div>
        {error ? <p className="text-[0.72rem] text-lanternfly">{error}</p> : null}
      </form>
    </motion.div>
  ) : null;

  return (
    <section>
      <div className="flex items-baseline justify-between gap-3">
        <p className="eyebrow">Roster</p>
        <p className="text-[0.72rem] text-fg-faint">
          {active} active {active === 1 ? "volunteer" : "volunteers"}
          {roster.length > active ? ` & ${roster.length - active} inactive` : ""}
        </p>
      </div>
      <button
        type="button"
        onClick={() => start(null)}
        className="mt-3 flex h-9 w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-hairline-strong text-[0.8rem] text-fg-muted transition-colors hover:text-fg"
      >
        + Add volunteer
      </button>
      <AnimatePresence initial={false}>{editing?.id === null ? <div key="new">{editor}</div> : null}</AnimatePresence>
      <table className="mt-3 w-full text-left text-[0.8rem]">
        <thead>
          <tr className="text-[0.62rem] tracking-[0.12em] text-fg-faint uppercase">
            <th className="pb-2 font-mono font-normal">Name</th>
            <th className="pb-2 font-mono font-normal">Role</th>
            <th className="pb-2 text-right font-mono font-normal">Skills</th>
          </tr>
        </thead>
        <tbody>
          {roster.map((volunteer) => (
            <RosterRow key={volunteer.id} volunteer={volunteer} open={editing?.id === volunteer.id} onEdit={() => start(volunteer)}>
              <AnimatePresence initial={false}>{editing?.id === volunteer.id ? <div key="edit">{editor}</div> : null}</AnimatePresence>
            </RosterRow>
          ))}
        </tbody>
      </table>
      {!roster.length ? (
        <p className="mt-2 text-[0.78rem] leading-relaxed text-fg-faint">
          Nobody yet. Add the stewards who come out, with what they’re certified to do: the planner only gives herbicide work to
          licensed applicators.
        </p>
      ) : null}
      <p className="mt-4 text-[0.68rem] text-fg-faint">† licensed applicators only. No phone numbers or emails are kept.</p>
    </section>
  );
}

function RosterRow({ volunteer, open, onEdit, children }: { volunteer: Volunteer; open: boolean; onEdit: () => void; children: React.ReactNode }) {
  return (
    <>
      <tr
        onClick={onEdit}
        className={`cursor-pointer border-t border-hairline transition-colors hover:bg-fg/[0.03] ${volunteer.active ? "" : "opacity-50"} ${open ? "bg-fg/[0.03]" : ""}`}
      >
        <td className="py-2 pr-2">
          <button type="button" onClick={onEdit} className="flex items-center gap-2.5 text-left" aria-expanded={open} aria-label={`Edit ${volunteer.name}`}>
            <Avatar name={volunteer.name} color={volunteer.color} />
            <span className="font-medium">{volunteer.name}</span>
          </button>
        </td>
        <td className="py-2 pr-2 text-fg-muted">{ROLES.find((r) => r.key === volunteer.role)?.label}</td>
        <td className="py-2 text-right">
          <span className="inline-flex flex-wrap justify-end gap-1">
            {volunteer.skills.length ? (
              volunteer.skills.map((skill) => (
                <span key={skill} className={`rounded-full px-1.5 py-px text-[0.64rem] ${skill === "herbicide_licensed" ? "bg-accent/15 text-fg" : "bg-fg/[0.06] text-fg-muted"}`}>
                  {SHORT[skill]}
                </span>
              ))
            ) : (
              <span className="text-[0.68rem] text-fg-faint">none</span>
            )}
          </span>
        </td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={3}>{children}</td>
        </tr>
      ) : null}
    </>
  );
}
