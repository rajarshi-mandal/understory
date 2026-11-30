"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { SpeciesDot } from "@/components/ui/Species";
import { daysUntil, dueLabel } from "@/lib/live/format";
import type { Reminder, ReminderKind, ReminderStatus } from "@/lib/live/types";
import { speciesInfo } from "@/lib/species";

const KIND: Record<ReminderKind, string> = {
  revisit_resprout: "Revisit",
  seasonal: "In season",
  fruiting: "Fruiting",
};

const spring = { type: "spring", duration: 0.35, bounce: 0.1 } as const;
const KIND_ORDER: ReminderKind[] = ["revisit_resprout", "seasonal", "fruiting"];
const byDue = (a: Reminder, b: Reminder) => a.due_date.localeCompare(b.due_date) || KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind);

export function RemindersPanel({
  reminders,
  today,
  propertyName,
  onUpdate,
  onPlan,
}: {
  reminders: Reminder[] | null;
  today: string;
  propertyName: (id: string | null) => string;
  onUpdate: (id: string, status: ReminderStatus) => Promise<void>;
  onPlan?: (propertyId: string) => void;
}) {
  const [showLater, setShowLater] = useState(false);
  const open = (reminders ?? []).filter((r) => r.status === "open").toSorted(byDue);
  const soon = open.filter((r) => daysUntil(r.due_date, today) <= 7);
  const later = open.filter((r) => daysUntil(r.due_date, today) > 7);
  const overdue = soon.filter((r) => daysUntil(r.due_date, today) < 0).length;

  return (
    <section>
      <div className="flex items-baseline justify-between gap-3">
        <p className="eyebrow">This week</p>
        <p className="text-[0.72rem] text-fg-faint">
          {reminders === null ? "…" : soon.length ? `${soon.length} to do${overdue ? ` · ${overdue} overdue` : ""}` : "all clear"}
        </p>
      </div>
      {reminders !== null && !soon.length ? (
        <p className="mt-3 text-[0.78rem] leading-relaxed text-fg-muted">
          Nothing needs to be visited this week. Reminders will appear here automatically after removals to check when
          invasives resprout, when burning bush turns red, and when a patch is bearing fruit.
        </p>
      ) : null}
      <ul className="mt-3 space-y-2">
        <AnimatePresence initial={false}>
          {soon.map((reminder) => (
            <ReminderItem key={reminder.id} reminder={reminder} today={today} propertyName={propertyName} onUpdate={onUpdate} onPlan={onPlan} />
          ))}
        </AnimatePresence>
      </ul>
      {later.length ? (
        <div className="mt-4">
          <button type="button" onClick={() => setShowLater((s) => !s)} className="text-[0.75rem] text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg">
            {showLater ? "Hide later ones" : `${later.length} later`}
          </button>
          {showLater ? (
            <ul className="mt-2 space-y-2">
              <AnimatePresence initial={false}>
                {later.map((reminder) => (
                  <ReminderItem key={reminder.id} reminder={reminder} today={today} propertyName={propertyName} onUpdate={onUpdate} />
                ))}
              </AnimatePresence>
            </ul>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function ReminderItem({
  reminder,
  today,
  propertyName,
  onUpdate,
  onPlan,
}: {
  reminder: Reminder;
  today: string;
  propertyName: (id: string | null) => string;
  onUpdate: (id: string, status: ReminderStatus) => Promise<void>;
  onPlan?: (propertyId: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const overdue = daysUntil(reminder.due_date, today) < 0;
  const act = async (status: ReminderStatus) => {
    setBusy(true);
    try {
      await onUpdate(reminder.id, status);
    } finally {
      setBusy(false);
    }
  };
  return (
    <motion.li
      layout
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: 24, transition: { duration: 0.2 } }}
      transition={spring}
      className="rounded-2xl border border-hairline bg-bg-raised/40 p-3"
    >
      <div className="flex items-center gap-2 text-[0.7rem]">
        <SpeciesDot species={reminder.species} className="size-2" />
        <span className="font-medium">{speciesInfo(reminder.species).label}</span>
        <span className="truncate text-fg-faint">{propertyName(reminder.property_id)}</span>
        <span className={`ml-auto shrink-0 font-mono text-[0.62rem] ${overdue ? "text-lanternfly" : "text-fg-muted"}`}>{dueLabel(reminder.due_date, today)}</span>
      </div>
      <p className="mt-1.5 text-[0.78rem] leading-snug text-pretty">{reminder.message}</p>
      <div className="mt-2.5 flex items-center gap-1.5">
        <span className="rounded-full bg-fg/[0.06] px-2 py-0.5 font-mono text-[0.58rem] tracking-[0.1em] text-fg-muted uppercase">{KIND[reminder.kind]}</span>
        {onPlan && reminder.property_id ? (
          <button
            type="button"
            onClick={() => onPlan(reminder.property_id!)}
            title="Plan a workday here"
            className="text-[0.7rem] whitespace-nowrap text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg"
          >
            Plan
          </button>
        ) : null}
        <span className="ml-auto flex gap-1">
          <button
            type="button"
            disabled={busy}
            onClick={() => act("dismissed")}
            className="h-7 rounded-full px-2.5 text-[0.7rem] text-fg-muted transition-colors hover:bg-fg/[0.06] hover:text-fg disabled:opacity-40"
          >
            Dismiss
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => act("done")}
            className="flex h-7 items-center gap-1 rounded-full border border-hairline-strong px-2.5 text-[0.7rem] transition-colors hover:border-safe hover:text-safe disabled:opacity-40"
          >
            <svg viewBox="0 0 12 12" className="size-2.5" aria-hidden="true">
              <path d="M2.5 6.4 5 8.7l4.6-5.2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            Done
          </button>
        </span>
      </div>
    </motion.li>
  );
}
