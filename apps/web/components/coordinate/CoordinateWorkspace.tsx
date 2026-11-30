"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { PlanDraft } from "@/components/plan/PlanForm";
import { PlanResults } from "@/components/plan/PlanResults";
import { MapStatus, Spinner } from "@/components/ui/Pending";
import { PANEL_WIDTH_PX, SHEET_PEEK_PX, WorkspacePanel } from "@/components/ui/WorkspacePanel";
import { currentSummaries, fetchLexingtonData, visitables, type LexingtonData, type PropertySummary, type Visitable } from "@/lib/data/lexington";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import type { Inset } from "@/lib/map/camera";
import {
  createWorkday,
  getWorkday,
  LiveApiError,
  listReminders,
  listVolunteers,
  listWorkdays,
  publishWorkday,
  putVolunteer,
  replanWorkday,
  updateReminder,
} from "@/lib/live/client";
import { clockAm, clockRange, dayLabel, formatCode, lexingtonToday, startMinutes } from "@/lib/live/format";
import { useDemoWorkday } from "@/lib/live/use-demo-workday";
import { useNow } from "@/lib/live/use-now";
import type { Reminder, ReminderStatus, Volunteer, WorkdayDetail, WorkdayStatus } from "@/lib/live/types";
import { Assignments } from "./Assignments";
import { RemindersPanel } from "./RemindersPanel";
import { RosterTable } from "./RosterTable";
import { toWorkdayCreate, WorkdayForm, type WorkdayDraft } from "./WorkdayForm";

const PlanMap = dynamic(() => import("@/components/plan/PlanMap"), {
  ssr: false,
  loading: () => (
    <div className="absolute inset-0 grid place-items-center">
      <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading terrain</p>
    </div>
  ),
});

const REMINDERS_WIDTH_PX = 340;
const spring = { type: "spring", duration: 0.4, bounce: 0.12 } as const;

type Tab = "workdays" | "roster" | "reminders";
type View = { kind: "list" } | { kind: "form" } | { kind: "workday"; id: string };

const STATUS: Record<WorkdayStatus, { label: string; className: string }> = {
  draft: { label: "Draft", className: "bg-fg/[0.07] text-fg-muted" },
  published: { label: "Published", className: "bg-accent/15 text-fg" },
  live: { label: "Live", className: "bg-safe/15 text-safe" },
  done: { label: "Done", className: "bg-fg/[0.05] text-fg-faint" },
};

function nextSaturday() {
  const today = new Date(`${lexingtonToday()}T12:00:00Z`);
  today.setUTCDate(today.getUTCDate() + ((6 - today.getUTCDay() + 7) % 7));
  return today.toISOString().slice(0, 10);
}

function defaultDraft(roster: Volunteer[], summaries: PropertySummary[], propertyId?: string): WorkdayDraft {
  const crew = roster.filter((v) => v.active && v.role !== "coordinator");
  return {
    title: "",
    date: nextSaturday(),
    startTime: "09:00",
    hours: 2,
    propertyIds: [propertyId ?? summaries.find((s) => s.standingCount > 0)?.id ?? summaries[0]?.id].filter(Boolean) as string[],
    crewIds: crew.map((v) => v.id),
    leaderId: crew.find((v) => v.role === "lead")?.id ?? crew[0]?.id ?? null,
  };
}

function StatusPill({ status }: { status: WorkdayStatus }) {
  const meta = STATUS[status];
  return (
    <span className={`inline-flex h-5 items-center gap-1 rounded-full px-2 font-mono text-[0.58rem] tracking-[0.12em] uppercase ${meta.className}`}>
      {status === "live" ? <span className="size-1.5 animate-pulse rounded-full bg-safe" /> : null}
      {meta.label}
    </span>
  );
}

export function CoordinateWorkspace({ summaries: serverSummaries }: { summaries: PropertySummary[] }) {
  const desktop = useMediaQuery("(min-width: 768px)", true);
  const wide = useMediaQuery("(min-width: 1180px)", true);
  const now = useNow(15_000);
  const [data, setData] = useState<LexingtonData | null>(null);
  const [roster, setRoster] = useState<Volunteer[] | null>(null);
  const [workdays, setWorkdays] = useState<WorkdayDetail[] | null>(null);
  const [reminders, setReminders] = useState<Reminder[] | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("workdays");
  const [view, setView] = useState<View>({ kind: "list" });
  const [draft, setDraft] = useState<WorkdayDraft | null>(null);
  const [selected, setSelected] = useState<WorkdayDetail | null>(null);
  const [pending, setPending] = useState<"plan" | "publish" | "replan" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [focusGroupId, setFocusGroupId] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(true);

  const summaries = useMemo(() => currentSummaries(serverSummaries, data), [serverSummaries, data]);
  const summariesById = useMemo(() => new Map(summaries.map((s) => [s.id, s])), [summaries]);
  const today = lexingtonToday(now);

  const failed = useCallback((e: unknown) => {
    if (e instanceof LiveApiError && (e.status === 0 || e.status === 503)) setOffline(e.message);
    else console.error(e);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchLexingtonData(controller.signal).then(setData, (e: unknown) => controller.signal.aborted || console.error(e));
    Promise.all([listVolunteers(controller.signal), listWorkdays(controller.signal), listReminders(controller.signal)])
      .then(([people, days, follow]) => {
        setRoster(people);
        setWorkdays(days);
        setReminders(follow);
        const linked = new URLSearchParams(window.location.search).get("workday");
        if (linked && days.some((d) => d.id === linked)) setView({ kind: "workday", id: linked });
      })
      .catch((e: unknown) => controller.signal.aborted || failed(e));
    return () => controller.abort();
  }, [failed]);

  const selectedId = view.kind === "workday" ? view.id : null;
  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    const load = () => getWorkday(selectedId, controller.signal).then(setSelected, (e: unknown) => controller.signal.aborted || failed(e));
    load();
    const timer = window.setInterval(load, 20_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [selectedId, failed]);

  useEffect(() => {
    if (view.kind !== "workday") return;
    window.history.replaceState(null, "", `?workday=${view.id}`);
    return () => window.history.replaceState(null, "", window.location.pathname);
  }, [view]);

  const shown = view.kind === "workday" && selected?.id === view.id ? selected : null;

  const refreshList = () => listWorkdays().then(setWorkdays, failed);

  const openForm = (propertyId?: string) => {
    setDraft(defaultDraft(roster ?? [], summaries, propertyId));
    setError(null);
    setTab("workdays");
    setView({ kind: "form" });
    setSheetOpen(true);
  };

  const plan = async () => {
    if (!draft) return;
    setPending("plan");
    setError(null);
    try {
      const created = await createWorkday(toWorkdayCreate(draft));
      setSelected(created);
      setView({ kind: "workday", id: created.id });
      setFocusGroupId(null);
      if (!desktop) setSheetOpen(false);
      void refreshList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(null);
    }
  };

  const act = async (kind: "publish" | "replan") => {
    if (!shown) return;
    setPending(kind);
    setError(null);
    try {
      setSelected(await (kind === "publish" ? publishWorkday(shown.id) : replanWorkday(shown.id)));
      void refreshList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(null);
    }
  };

  const saveVolunteer = async (id: string, volunteer: Omit<Volunteer, "id" | "color">) => {
    const saved = await putVolunteer(id, volunteer);
    setRoster((list) => (list?.some((v) => v.id === id) ? list.map((v) => (v.id === id ? saved : v)) : [...(list ?? []), saved]));
  };

  const updateReminderStatus = async (id: string, status: ReminderStatus) => {
    const saved = await updateReminder(id, status);
    setReminders((list) => (list ?? []).map((r) => (r.id === id ? saved : r)));
  };

  const targets = useMemo(() => {
    const all = new Map<string, Visitable>(data ? visitables(data) : []);
    for (const p of shown?.patches ?? []) {
      if (!all.has(p.id)) all.set(p.id, { id: p.id, kind: "patch", species: p.species, point: [p.lon, p.lat], property_id: p.property_id, area_m2: p.area_m2 });
    }
    return all;
  }, [data, shown]);

  const planDraft: PlanDraft | null = shown
    ? {
        propertyIds: shown.property_ids,
        date: shown.date,
        hours: shown.minutes_available / 60,
        crew: shown.volunteers.filter((v) => shown.volunteer_ids.includes(v.id)).map(({ id, name, skills }) => ({ id, name, skills })),
      }
    : null;

  const getInset = useCallback(
    (): Inset =>
      desktop
        ? { top: 72, right: wide ? REMINDERS_WIDTH_PX + 32 : 0, bottom: 24, left: PANEL_WIDTH_PX + 32 }
        : { top: 72, right: 0, bottom: sheetOpen ? Math.round(window.innerHeight * 0.62) : SHEET_PEEK_PX, left: 0 },
    [desktop, wide, sheetOpen],
  );

  const mapPropertyIds = shown?.property_ids ?? (view.kind === "form" && draft ? draft.propertyIds : []);
  const openReminders = (reminders ?? []).filter((r) => r.status === "open");
  const dueSoon = openReminders.filter((r) => r.due_date <= new Date(Date.parse(`${today}T12:00:00Z`) + 7 * 86_400_000).toISOString().slice(0, 10)).length;
  const tabs: { key: Tab; label: string; hidden?: boolean }[] = [
    { key: "workdays", label: "Workdays" },
    { key: "roster", label: "Roster" },
    { key: "reminders", label: dueSoon ? `This week · ${dueSoon}` : "This week", hidden: wide },
  ];
  const remindersPanel = (
    <RemindersPanel
      reminders={reminders}
      today={today}
      propertyName={(id) => (id ? (summariesById.get(id)?.name ?? id) : "Unmapped")}
      onUpdate={updateReminderStatus}
      onPlan={roster ? (propertyId) => openForm(propertyId) : undefined}
    />
  );

  const back = (
    <button
      type="button"
      onClick={() => {
        setView({ kind: "list" });
        setSelected(null);
        setFocusGroupId(null);
        setError(null);
      }}
      className="-ml-2 flex h-9 items-center gap-2 rounded-full px-2 text-[0.85rem] text-fg-muted transition-colors hover:text-fg"
    >
      <span aria-hidden="true">←</span> All workdays
    </button>
  );

  return (
    <main className="absolute inset-0">
      <h1 className="sr-only">Volunteer workdays</h1>
      <PlanMap
        data={data}
        summaries={summaries}
        propertyIds={mapPropertyIds}
        plan={shown?.plan ?? null}
        focusGroupId={focusGroupId}
        visitables={targets}
        getInset={getInset}
      />
      <MapStatus
        label={pending === "plan" ? "Planning the workday" : pending === "replan" ? "Replanning" : null}
        left={desktop ? PANEL_WIDTH_PX + 32 : 0}
        right={desktop && wide ? REMINDERS_WIDTH_PX + 32 : 0}
      />

      <WorkspacePanel
        label="Workdays"
        desktop={desktop}
        open={sheetOpen}
        onToggle={() => setSheetOpen((open) => !open)}
        header={
          view.kind === "list" || tab !== "workdays" ? (
            <div className="w-full">
              <h2 className="font-display text-[1.75rem] leading-[1.02] tracking-[-0.03em] text-balance">
                {tab === "roster" ? "Who’s coming out?" : tab === "reminders" ? "What needs a visit?" : "Plan it, publish it, watch it."}
              </h2>
              <div className="mt-4 flex gap-1 rounded-full bg-fg/[0.05] p-1" role="tablist" aria-label="Workdays">
                {tabs
                  .filter((t) => !t.hidden)
                  .map((t) => (
                    <button
                      key={t.key}
                      type="button"
                      role="tab"
                      aria-selected={tab === t.key}
                      onClick={() => setTab(t.key)}
                      className={`relative h-8 flex-1 rounded-full text-[0.78rem] transition-colors ${tab === t.key ? "text-fg" : "text-fg-muted hover:text-fg"}`}
                    >
                      {tab === t.key ? <motion.span layoutId="coordinate-tab" transition={spring} className="absolute inset-0 -z-10 rounded-full bg-bg-raised shadow-sm" /> : null}
                      {t.label}
                    </button>
                  ))}
              </div>
            </div>
          ) : (
            <div className="w-full">
              {back}
              {view.kind === "form" ? (
                <h2 className="font-display mt-2 text-[1.6rem] leading-[1.05] tracking-[-0.03em]">A new workday</h2>
              ) : shown ? (
                <>
                  <div className="mt-2 flex items-center gap-2">
                    <StatusPill status={shown.status} />
                    <span className="font-mono text-[0.68rem] text-fg-muted">
                      {dayLabel(shown.date)} from {clockRange(shown.starts_at, shown.ends_at)}
                    </span>
                  </div>
                  <h2 className="font-display mt-2 text-[1.6rem] leading-[1.05] tracking-[-0.03em] text-balance">{shown.title}</h2>
                </>
              ) : (
                <p className="eyebrow mt-3 animate-pulse normal-case tracking-[0.04em]">Loading</p>
              )}
            </div>
          )
        }
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={tab === "workdays" ? `${tab}:${view.kind}` : tab}
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -18 }}
            transition={spring}
            className="px-5 pt-5 pb-8"
          >
            {offline ? (
              <p className="mb-5 rounded-2xl border border-lanternfly/40 p-3 text-[0.78rem] leading-relaxed text-fg-muted">
                {offline} Workdays need it running.
              </p>
            ) : null}
            {tab === "roster" ? (
              roster ? <RosterTable roster={roster} onSave={saveVolunteer} /> : <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading the roster</p>
            ) : tab === "reminders" ? (
              remindersPanel
            ) : view.kind === "form" && draft && roster ? (
              <WorkdayForm summaries={summaries} roster={roster} draft={draft} onChange={setDraft} onSubmit={plan} pending={pending === "plan"} error={error} />
            ) : view.kind === "workday" ? (
              shown ? (
                shown.status === "draft" && shown.plan && planDraft ? (
                  <div>
                    <PlanResults
                      plan={shown.plan}
                      draft={planDraft}
                      visitables={targets}
                      summaries={summariesById}
                      focusGroupId={focusGroupId}
                      onFocusGroup={setFocusGroupId}
                      dayStartMin={startMinutes(shown)}
                    />
                    <div className="sticky bottom-0 -mx-5 mt-6 border-t border-hairline bg-bg-raised/80 px-5 pt-4 pb-5 backdrop-blur-xl">
                      <p className="text-[0.75rem] leading-relaxed text-fg-muted">
                        Publishing sends each volunteer their group’s stops and issues the crew’s join code.
                      </p>
                      {error ? <p className="mt-2 text-[0.8rem] text-lanternfly">{error}</p> : null}
                      <div className="mt-3 flex gap-2">
                        <button
                          type="button"
                          disabled={pending !== null}
                          onClick={() => act("replan")}
                          className="flex h-12 items-center gap-2 rounded-full border border-hairline-strong bg-bg-raised px-4 text-[0.85rem] text-fg-muted transition-colors hover:text-fg disabled:opacity-40"
                        >
                          {pending === "replan" ? (
                            <>
                              <Spinner /> Replanning…
                            </>
                          ) : (
                            "Replan"
                          )}
                        </button>
                        <button
                          type="button"
                          disabled={pending !== null}
                          onClick={() => act("publish")}
                          className="flex h-12 flex-1 items-center justify-between rounded-full bg-fg pr-2 pl-5 text-[0.92rem] font-medium text-bg transition-[transform,opacity] hover:scale-[1.01] active:scale-[0.99] disabled:opacity-40"
                        >
                          {pending === "publish" ? "Publishing…" : "Publish to the crew"}
                          <span className="grid size-8 place-items-center rounded-full bg-bg/15">→</span>
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <Assignments workday={shown} focusGroupId={focusGroupId} onFocusGroup={setFocusGroupId} />
                )
              ) : (
                <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading the workday</p>
              )
            ) : (
              <WorkdayList workdays={workdays} onOpen={(id) => setView({ kind: "workday", id })} onNew={roster ? () => openForm() : undefined} />
            )}
          </motion.div>
        </AnimatePresence>
      </WorkspacePanel>

      {wide ? (
        <aside aria-label="This week" className="glass absolute top-[76px] right-4 bottom-4 z-20 overflow-hidden rounded-[1.6rem]" style={{ width: REMINDERS_WIDTH_PX }}>
          <div className="no-scrollbar h-full overflow-y-auto px-5 pt-5 pb-6">{remindersPanel}</div>
        </aside>
      ) : null}
    </main>
  );
}

function WorkdayList({ workdays, onOpen, onNew }: { workdays: WorkdayDetail[] | null; onOpen: (id: string) => void; onNew?: () => void }) {
  const router = useRouter();
  const demo = useDemoWorkday((id) => router.push(`/live?workday=${id}`));
  if (workdays === null) return <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading workdays</p>;
  const order: WorkdayStatus[] = ["live", "published", "draft", "done"];
  const sorted = workdays.toSorted(
    (a, b) => order.indexOf(a.status) - order.indexOf(b.status) || (a.status === "done" ? b.date.localeCompare(a.date) : a.date.localeCompare(b.date)),
  );
  return (
    <div className="space-y-5">
      <button
        type="button"
        onClick={onNew}
        disabled={!onNew}
        className="flex h-12 w-full items-center justify-between rounded-full bg-fg pr-2 pl-6 text-[0.95rem] font-medium text-bg transition-[transform,opacity] hover:scale-[1.01] active:scale-[0.99] disabled:opacity-40"
      >
        New workday
        <span className="grid size-8 place-items-center rounded-full bg-bg/15">+</span>
      </button>
      {demo.offered ? (
        <div>
          <button
            type="button"
            onClick={demo.start}
            disabled={demo.starting}
            className="flex h-12 w-full items-center justify-between rounded-full border border-hairline-strong pr-2 pl-6 text-[0.95rem] font-medium transition-transform hover:scale-[1.01] active:scale-[0.99] disabled:cursor-wait"
          >
            {demo.label}
            <span className="grid size-8 place-items-center rounded-full bg-fg/[0.06]">{demo.starting ? <Spinner /> : "▶"}</span>
          </button>
          <p className="mt-2 px-1 text-center text-[0.72rem] leading-snug text-fg-faint">{demo.note}</p>
        </div>
      ) : null}
      {sorted.length ? (
        <ul className="space-y-2">
          {sorted.map((w) => {
            return (
              <li key={w.id}>
                <button
                  type="button"
                  onClick={() => onOpen(w.id)}
                  className={`w-full rounded-2xl border p-3.5 text-left transition-colors hover:border-hairline-strong ${w.status === "done" ? "border-hairline opacity-70" : "border-hairline"}`}
                >
                  <span className="flex items-center gap-2">
                    <StatusPill status={w.status} />
                    <span className="font-mono text-[0.66rem] text-fg-muted">
                      {dayLabel(w.date)} at {clockAm(w.starts_at)}
                    </span>
                    {w.join_code && w.status !== "done" ? (
                      <span className="ml-auto font-mono text-[0.68rem] tracking-[0.08em] text-fg">{formatCode(w.join_code)}</span>
                    ) : null}
                  </span>
                  <span className="mt-1.5 block text-[0.92rem] font-medium">{w.title}</span>
                  <span className="mt-0.5 block text-[0.72rem] text-fg-faint">
                    {w.volunteer_ids.length} {w.volunteer_ids.length === 1 ? "volunteer" : "volunteers"}, {w.minutes_available / 60}{" "}
                    {w.minutes_available === 60 ? "hour" : "hours"}
                    {w.demo ? ", demo replay" : ""}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-[0.8rem] leading-relaxed text-fg-muted">
          No workdays listed yet. Pick a place, date, and crew from the roster. The planner routes everyone, and publishing the
          workday lets people see their assignments on their phones.
        </p>
      )}
    </div>
  );
}
