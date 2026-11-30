"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Spinner } from "@/components/ui/Pending";
import { PANEL_WIDTH_PX, SHEET_PEEK_PX, WorkspacePanel } from "@/components/ui/WorkspacePanel";
import { fetchLexingtonData, type LexingtonData } from "@/lib/data/lexington";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import type { Inset } from "@/lib/map/camera";
import { endWorkday, listWorkdays, markRead, sendMessage, startWorkday } from "@/lib/live/client";
import { clockAt, crewOf, dayLabel } from "@/lib/live/format";
import type { Message, Workday } from "@/lib/live/types";
import { useDemoWorkday } from "@/lib/live/use-demo-workday";
import { useLiveWorkday } from "@/lib/live/use-live-workday";
import { ActivityFeed, Counters, CrewList, DaySummary, feedOf, Inbox, StatusChips, WorkdayHeading } from "./LivePanels";
import type { MapFocus } from "./LiveMap";

const LiveMap = dynamic(() => import("./LiveMap"), {
  ssr: false,
  loading: () => (
    <div className="absolute inset-0 grid place-items-center">
      <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading terrain</p>
    </div>
  ),
});

const INBOX_WIDTH_PX = 360;
const spring = { type: "spring", duration: 0.4, bounce: 0.12 } as const;
type Tab = "crew" | "activity" | "inbox";

export function LiveWorkspace() {
  const desktop = useMediaQuery("(min-width: 768px)", true);
  const wide = useMediaQuery("(min-width: 1180px)", true);
  const [workdayId, setWorkdayId] = useState<string | null>(() =>
    typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("workday"),
  );
  const [choices, setChoices] = useState<Workday[] | null>(null);
  const [data, setData] = useState<LexingtonData | null>(null);
  const [tab, setTab] = useState<Tab>("crew");
  const [sheetOpen, setSheetOpen] = useState(false);
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null);
  const [focus, setFocus] = useState<MapFocus>(null);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [dismissedToast, setDismissedToast] = useState<string | null>(null);
  const live = useLiveWorkday(workdayId);
  const { workday } = live;

  useEffect(() => {
    if (workdayId) return;
    const controller = new AbortController();
    listWorkdays(controller.signal)
      .then((all) => {
        const open = all.filter((w) => w.status === "live" || w.status === "published");
        const pick = open.find((w) => w.status === "live") ?? open[0];
        if (pick) setWorkdayId(pick.id);
        else setChoices(all.filter((w) => w.status === "done").slice(-5).reverse());
      })
      .catch(() => setChoices([]));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (workdayId) window.history.replaceState(null, "", `?workday=${workdayId}`);
  }, [workdayId]);

  useEffect(() => {
    const controller = new AbortController();
    fetchLexingtonData(controller.signal).then(setData, (e: unknown) => {
      if (!controller.signal.aborted) console.error("Map layers failed to load", e);
    });
    return () => controller.abort();
  }, []);

  const crew = useMemo(() => crewOf(workday), [workday]);
  const patches = useMemo(() => new Map(workday?.patches.map((p) => [p.id, p]) ?? []), [workday]);
  const feed = useMemo(() => feedOf(workday, live.tasks, live.messages, crew, patches), [workday, live.tasks, live.messages, crew, patches]);
  const leaderId = workday?.leader_id ?? null;
  const inboxVisible = wide || tab === "inbox";
  const unread = [...live.messages.values()].filter((m) => leaderId && m.from_id !== leaderId && !m.read_by.includes(leaderId)).length;

  const lastArrival = live.arrivals.at(-1) ?? null;
  const arrived = lastArrival ? live.messages.get(lastArrival) : undefined;
  const toast = arrived && arrived.from_id !== leaderId && lastArrival !== dismissedToast ? arrived : null;
  useEffect(() => {
    if (!lastArrival) return;
    const timer = window.setTimeout(() => setDismissedToast(lastArrival), 7000);
    return () => window.clearTimeout(timer);
  }, [lastArrival]);

  const receipted = useRef(new Set<string>());
  useEffect(() => {
    if (!workdayId || !leaderId || !inboxVisible) return;
    for (const message of live.messages.values()) {
      if (message.from_id === leaderId || message.read_by.includes(leaderId) || receipted.current.has(message.id)) continue;
      receipted.current.add(message.id);
      markRead(workdayId, message.id, leaderId).catch(() => receipted.current.delete(message.id));
    }
  }, [workdayId, leaderId, inboxVisible, live.messages]);

  const selectMessage = useCallback(
    (id: string) => {
      setSelectedMessageId(id);
      const message = live.messages.get(id);
      if (!wide) setTab("inbox");
      if (!desktop) setSheetOpen(true);
      if (message?.lat !== null && message?.lat !== undefined && message.lon !== null) {
        setFocus({ kind: "point", point: [message.lon, message.lat], nonce: Date.now() });
      }
    },
    [live.messages, wide, desktop],
  );

  const showOnMap = useCallback((message: Message) => {
    setSelectedMessageId(message.id);
    if (message.lat !== null && message.lon !== null) setFocus({ kind: "point", point: [message.lon, message.lat], nonce: Date.now() });
    if (!desktop) setSheetOpen(false);
  }, [desktop]);

  const focusVolunteer = useCallback(
    (id: string) => {
      const ping = live.locations.get(id);
      if (ping) setFocus({ kind: "point", point: [ping.lon, ping.lat], nonce: Date.now() });
      if (!desktop) setSheetOpen(false);
    },
    [live.locations, desktop],
  );

  const act = async (action: (id: string) => Promise<unknown>) => {
    if (!workdayId) return;
    setBusy(true);
    setActionError(null);
    try {
      await action(workdayId);
      setConfirmEnd(false);
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const send = useCallback(
    async (toId: string | null, body: string) => {
      if (!workdayId || !leaderId) return;
      await sendMessage(workdayId, { from_id: leaderId, to_id: toId, kind: "text", body });
    },
    [workdayId, leaderId],
  );

  const getInset = useCallback(
    (): Inset =>
      desktop
        ? { top: 72, right: wide ? INBOX_WIDTH_PX + 32 : 0, bottom: 24, left: PANEL_WIDTH_PX + 32 }
        : { top: 72, right: 0, bottom: sheetOpen ? Math.round(window.innerHeight * 0.62) : SHEET_PEEK_PX, left: 0 },
    [desktop, wide, sheetOpen],
  );

  const status = workday?.status ?? null;
  const isLive = status === "live";
  const tabs: { key: Tab; label: string; hidden?: boolean }[] = [
    { key: "crew", label: "Crew" },
    { key: "activity", label: "Activity" },
    { key: "inbox", label: unread ? `Inbox · ${unread}` : "Inbox", hidden: wide },
  ];

  const controls = workday ? (
    <div className="mt-3.5">
      {status === "published" ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => act(startWorkday)}
          className="flex h-10 items-center gap-2 rounded-full bg-fg px-4 text-[0.82rem] font-medium text-bg transition-opacity disabled:opacity-40"
        >
          Start the workday <span aria-hidden="true">→</span>
        </button>
      ) : null}
      {isLive && !confirmEnd ? (
        <button
          type="button"
          onClick={() => setConfirmEnd(true)}
          className="h-9 rounded-full border border-hairline-strong px-3.5 text-[0.78rem] text-fg-muted transition-colors hover:text-fg"
        >
          End workday
        </button>
      ) : null}
      {isLive && confirmEnd ? (
        <div className="rounded-2xl border border-hairline-strong p-3 text-[0.75rem] leading-relaxed text-fg-muted">
          Ending closes the live window. Every location ping is deleted; the day’s totals are kept.
          <div className="mt-2.5 flex gap-2">
            <button type="button" disabled={busy} onClick={() => act(endWorkday)} className="h-8 rounded-full bg-fg px-3.5 text-[0.75rem] font-medium text-bg disabled:opacity-40">
              End it now
            </button>
            <button type="button" onClick={() => setConfirmEnd(false)} className="h-8 rounded-full px-3 text-[0.75rem] hover:text-fg">
              Keep going
            </button>
          </div>
        </div>
      ) : null}
      {actionError ? <p className="mt-2 text-[0.75rem] text-lanternfly">{actionError}</p> : null}
    </div>
  ) : null;

  const inbox = workday ? (
    <Inbox
      workday={workday}
      crew={crew}
      messages={live.messages}
      selectedId={selectedMessageId}
      onSelect={selectMessage}
      onShowOnMap={showOnMap}
      onSend={send}
      className="h-full"
    />
  ) : null;

  return (
    <main className="absolute inset-0">
      <h1 className="sr-only">Live workday</h1>
      <LiveMap
        data={data}
        workday={workday}
        crew={crew}
        tasks={live.tasks}
        locations={live.locations}
        messages={live.messages}
        selectedMessageId={selectedMessageId}
        onSelectMessage={selectMessage}
        focus={focus}
        getInset={getInset}
      />

      {workday ? (
        <WorkspacePanel
          label="Live workday"
          desktop={desktop}
          open={sheetOpen}
          onToggle={() => setSheetOpen((open) => !open)}
          header={
            <div className="w-full">
              <div className="flex items-center justify-between gap-2">
                <StatusChips status={status} demo={live.demo} connection={live.connection} />
                <Link href={`/workdays?workday=${workday.id}`} className="shrink-0 text-[0.72rem] text-fg-muted transition-colors hover:text-fg">
                  Workdays
                </Link>
              </div>
              <WorkdayHeading workday={workday} progress={live.progress} compact={!desktop} />
              {desktop ? controls : null}
            </div>
          }
        >
          <div className="space-y-6 px-5 pt-5 pb-8">
            {status === "done" ? <DaySummary workday={workday} /> : null}
            <Counters progress={live.progress} tasks={live.tasks} crew={crew} />
            {desktop ? null : controls}
            <div className="flex gap-1 rounded-full bg-fg/[0.05] p-1" role="tablist" aria-label="Live panels">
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
                    {tab === t.key ? <motion.span layoutId="live-tab" transition={spring} className="absolute inset-0 -z-10 rounded-full bg-bg-raised shadow-sm" /> : null}
                    {t.label}
                  </button>
                ))}
            </div>
            {tab === "crew" ? (
              <CrewList crew={crew} progress={live.progress} tasks={live.tasks} patches={patches} simulated={live.simulated} live={isLive} onFocus={focusVolunteer} />
            ) : null}
            {tab === "activity" ? <ActivityFeed items={feed} onSelectMessage={selectMessage} /> : null}
            {tab === "inbox" && !wide ? <div className="-mx-5 h-[min(36rem,70dvh)]">{inbox}</div> : null}
            {tab === "crew" && desktop ? <ActivityFeed items={feed.slice(0, 12)} onSelectMessage={selectMessage} /> : null}
          </div>
        </WorkspacePanel>
      ) : null}

      {workday && wide ? (
        <aside aria-label="Lead Steward inbox" className="glass absolute top-[76px] right-4 bottom-4 z-20 flex flex-col overflow-hidden rounded-[1.6rem]" style={{ width: INBOX_WIDTH_PX }}>
          {inbox}
        </aside>
      ) : null}

      <AnimatePresence>
        {toast ? (
          <motion.button
            key={toast.id}
            type="button"
            initial={{ opacity: 0, y: -12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={spring}
            onClick={() => {
              selectMessage(toast.id);
              setDismissedToast(toast.id);
            }}
            style={{ left: `calc(50% + ${(getInset().left - getInset().right) / 2}px)` }}
            className="glass absolute top-[84px] z-30 w-[min(24rem,calc(100vw-2rem))] -translate-x-1/2 rounded-2xl px-4 py-3 text-left"
          >
            <span className="flex items-center gap-2 text-[0.72rem]">
              <span className="size-2 rounded-full" style={{ background: crew.find((c) => c.id === toast.from_id)?.color }} />
              <span className="font-medium">{crew.find((c) => c.id === toast.from_id)?.name ?? toast.from_id}</span>
              <span className="text-fg-faint">{toast.kind === "help" ? "needs help" : toast.kind === "found" ? "found something" : "sent a message"}</span>
              <span className="ml-auto font-mono text-[0.62rem] text-fg-faint">{clockAt(toast.at)}</span>
            </span>
            <span className="mt-1 line-clamp-2 block text-[0.8rem] leading-snug">{toast.body}</span>
          </motion.button>
        ) : null}
      </AnimatePresence>

      {!workdayId && choices ? <NoWorkday choices={choices} onDemo={setWorkdayId} /> : null}
    </main>
  );
}

function NoWorkday({ choices, onDemo }: { choices: Workday[]; onDemo: (workdayId: string) => void }) {
  const demo = useDemoWorkday(onDemo);
  const offered = demo.offered;
  return (
    <div className="pointer-events-none absolute inset-0 z-20 grid place-items-center px-4">
      <div className="glass pointer-events-auto w-full max-w-[26rem] rounded-[1.6rem] p-6">
        <p className="eyebrow">Live view</p>
        <h2 className="font-display mt-3 text-[clamp(1.1rem,5.4vw,1.5rem)] leading-tight tracking-[-0.03em] whitespace-nowrap">
          No workday is out on the trails.
        </h2>
        <p className="mt-2 text-[0.85rem] leading-relaxed text-fg-muted">
          Publish one in Workdays and start it here to see the crew’s positions, tasks, and messages show up live.
        </p>
        {offered ? (
          <>
            <button
              type="button"
              onClick={demo.start}
              disabled={demo.starting}
              className="mt-5 flex h-11 w-full items-center justify-between rounded-full bg-fg pr-2 pl-5 text-[0.9rem] font-medium text-bg disabled:cursor-wait"
            >
              {demo.label}
              <span className="grid size-7 place-items-center rounded-full bg-bg/15">{demo.starting ? <Spinner tone="bg" /> : "▶"}</span>
            </button>
            <p className="mt-2 text-center text-[0.72rem] leading-snug text-fg-faint">{demo.note}</p>
          </>
        ) : null}
        <Link
          href="/workdays"
          className={`${offered ? "mt-4 border border-hairline" : "mt-5 bg-fg text-bg"} flex h-11 items-center justify-between rounded-full pr-2 pl-5 text-[0.9rem] font-medium`}
        >
          Set up a workday{" "}
          <span className={`grid size-7 place-items-center rounded-full ${offered ? "bg-fg/[0.06]" : "bg-bg/15"}`}>→</span>
        </Link>
        {choices.length ? (
          <>
            <p className="eyebrow mt-6">Recent</p>
            <ul className="mt-2 space-y-1">
              {choices.map((w) => (
                <li key={w.id}>
                  <a href={`/live?workday=${w.id}`} className="flex justify-between rounded-xl px-2 py-1.5 text-[0.8rem] hover:bg-fg/[0.05]">
                    <span>{w.title}</span>
                    <span className="font-mono text-[0.68rem] text-fg-faint">{dayLabel(w.date)}</span>
                  </a>
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </div>
    </div>
  );
}
