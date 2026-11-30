"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Counter } from "@/components/ui/Counter";
import { SpeciesDot } from "@/components/ui/Species";
import { photoUrl } from "@/lib/live/client";
import { ago, clockAm, clockAt, onWorkdayClock, type CrewInfo } from "@/lib/live/format";
import type { Connection } from "@/lib/live/use-live-workday";
import { useNow } from "@/lib/live/use-now";
import type { Demo, Message, MessageKind, PatchPoint, Progress, TaskStatus, WorkdayDetail } from "@/lib/live/types";
import { formatNumber } from "@/lib/format";
import { speciesInfo } from "@/lib/species";

const spring = { type: "spring", duration: 0.5, bounce: 0.12 } as const;
const species = (key: string) => speciesInfo(key).label.toLowerCase().replace("oriental ", "");

export function StatusChips({ status, demo, connection }: { status: WorkdayDetail["status"] | null; demo: boolean; connection: Connection }) {
  const live = status === "live";
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span
        className={`inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 font-mono text-[0.62rem] tracking-[0.14em] uppercase ${
          live ? "bg-safe/15 text-safe" : "bg-fg/[0.06] text-fg-muted"
        }`}
      >
        <span className={`size-1.5 rounded-full ${live ? "animate-pulse bg-safe" : "bg-fg-faint"}`} />
        {status === "live" ? "Live" : status === "done" ? "Ended" : status === "published" ? "Not started" : status ?? "…"}
      </span>
      {demo ? (
        <span
          title="Simulated volunteers from the replay tool (services/api/scripts/replay_workday.py) are on this map"
          className="inline-flex h-6 items-center gap-1.5 rounded-full bg-inspect/15 px-2.5 font-mono text-[0.62rem] tracking-[0.14em] text-inspect uppercase"
        >
          <svg viewBox="0 0 10 10" className="size-2" aria-hidden="true">
            <path d="M2 1.5v7l6-3.5z" fill="currentColor" />
          </svg>
          Demo replay
        </span>
      ) : null}
      {connection !== "live" ? (
        <span className="inline-flex h-6 items-center rounded-full px-2 font-mono text-[0.62rem] tracking-[0.1em] text-fg-faint uppercase">
          {connection === "connecting" ? "Connecting…" : connection === "reconnecting" ? "Reconnecting…" : "Offline, retrying"}
        </span>
      ) : null}
    </div>
  );
}

export function WorkdayHeading({ workday, progress, compact }: { workday: WorkdayDetail; progress: Progress | null; compact: boolean }) {
  return (
    <div>
      <h2 className={`font-display mt-3 leading-[1.05] tracking-[-0.03em] text-balance ${compact ? "text-[1.3rem]" : "text-[1.6rem]"}`}>
        {workday.title}
      </h2>
      {compact ? (
        <p className="font-mono tabular mt-1.5 text-[0.75rem] text-fg-muted">
          <span className="text-fg">
            <Counter value={progress?.tasks_done ?? 0} />/{progress?.tasks_total ?? 0}
          </span>{" "}
          tasks · <Counter value={progress?.person_min_worked ?? 0} /> min ·{" "}
          <span className="text-safe">
            <Counter value={Math.round(preventedSoFar(progress).done)} />
          </span>{" "}
          m²
        </p>
      ) : (
        <p className="mt-1.5 font-mono text-[0.68rem] tracking-[0.04em] text-fg-muted">
          {clockAt(workday.starts_at)} to {clockAt(workday.ends_at)}
          {workday.join_code ? `, join code ${workday.join_code}` : ""}
        </p>
      )}
    </div>
  );
}

function preventedSoFar(progress: Pick<Progress, "prevented_m2_done" | "prevented_m2_planned" | "prevented_m2_planned_joint"> | null) {
  const planned = progress?.prevented_m2_planned ?? 0;
  const total = progress?.prevented_m2_planned_joint ?? planned;
  return { done: planned ? ((progress?.prevented_m2_done ?? 0) / planned) * total : 0, total };
}

export function Counters({ progress, tasks, crew }: { progress: Progress | null; tasks: ReadonlyMap<string, TaskStatus>; crew: CrewInfo[] }) {
  const { done, total } = preventedSoFar(progress);
  const colors = new Map(crew.map((c) => [c.id, c.color]));
  const segments = [...tasks.values()].sort((a, b) => Number(b.status === "done") - Number(a.status === "done") || a.seq - b.seq);
  return (
    <section className="grid grid-cols-[1fr_1fr_1.35fr] gap-x-4 gap-y-3 border-b border-hairline pb-5">
      <div>
        <p className="eyebrow">Tasks</p>
        <p className="font-mono tabular mt-1.5 text-[1.9rem] leading-none tracking-[-0.04em]">
          <Counter value={progress?.tasks_done ?? 0} />
          <span className="text-[0.55em] tracking-normal text-fg-faint">/{progress?.tasks_total ?? 0}</span>
        </p>
      </div>
      <div>
        <p className="eyebrow">Minutes</p>
        <p className="font-mono tabular mt-1.5 text-[1.9rem] leading-none tracking-[-0.04em]">
          <Counter value={progress?.person_min_worked ?? 0} />
        </p>
      </div>
      <div>
        <p className="eyebrow">m² prevented</p>
        <p className="font-mono tabular mt-1.5 text-[1.9rem] leading-none tracking-[-0.04em] text-safe">
          <Counter value={Math.round(done)} />
        </p>
      </div>
      <div className="col-span-3 flex h-1.5 gap-0.5" aria-hidden="true">
        {segments.map((task) => (
          <span
            key={task.patch_id}
            className={`h-full flex-1 rounded-full transition-colors duration-700 ${task.status === "in_progress" ? "animate-pulse" : ""}`}
            style={{
              background:
                task.status === "done" ? "var(--color-safe)" : task.status === "in_progress" ? colors.get(task.volunteer_id) : "var(--hairline-strong)",
            }}
          />
        ))}
      </div>
      <p className="col-span-3 text-[0.72rem] leading-relaxed text-fg-muted">
        <span className="font-mono tabular text-fg">{formatNumber(done)}</span> of{" "}
        <span className="font-mono tabular">{formatNumber(total)}</span> m² prevented so far.
      </p>
    </section>
  );
}

export function CrewList({
  crew,
  progress,
  tasks,
  patches,
  simulated,
  live,
  onFocus,
}: {
  crew: CrewInfo[];
  progress: Progress | null;
  tasks: ReadonlyMap<string, TaskStatus>;
  patches: ReadonlyMap<string, PatchPoint>;
  simulated: ReadonlySet<string>;
  live: boolean;
  onFocus: (volunteerId: string) => void;
}) {
  const now = useNow(1000);
  const per = new Map(progress?.per_volunteer.map((v) => [v.volunteer_id, v]) ?? []);
  return (
    <section>
      <p className="eyebrow">Crew</p>
      <ul className="mt-3 space-y-1">
        {crew.map((member) => {
          const p = per.get(member.id);
          const mine = member.groupId
            ? [...tasks.values()].filter((t) => (t.group_id ?? t.volunteer_id) === member.groupId).sort((a, b) => a.seq - b.seq)
            : [];
          const working = mine.find((t) => t.status === "in_progress");
          const next = mine.find((t) => t.status === "pending");
          const label = (t: TaskStatus) => species(patches.get(t.patch_id)?.species ?? "patch");
          const doing = !member.groupId
            ? "Supervision and Coordination"
            : !live
              ? mine.length
                ? `${mine.length} ${mine.length === 1 ? "stop" : "stops"}`
                : "No stops: surveying"
              : working
                ? `Working on ${label(working)}`
                : next
                  ? `Heading to ${label(next)}`
                  : mine.length
                    ? "All done"
                    : "Surveying for new patches";
          const total = p?.total ?? mine.length;
          const doneCount = p?.done ?? mine.filter((t) => t.status === "done").length;
          return (
            <li key={member.id}>
              <button
                type="button"
                onClick={() => onFocus(member.id)}
                disabled={!p?.last_lat}
                className="w-full rounded-2xl px-2.5 py-2 text-left transition-colors enabled:hover:bg-fg/[0.04]"
              >
                <span className="flex items-center gap-2.5">
                  <span className="size-2.5 shrink-0 rounded-full ring-2 ring-bg" style={{ background: member.color }} />
                  <span className="text-[0.88rem] font-medium">{member.name}</span>
                  {member.groupName ? <span className="text-[0.68rem] text-fg-faint">{member.groupName}</span> : null}
                  {simulated.has(member.id) ? (
                    <span className="rounded-full bg-inspect/15 px-1.5 font-mono text-[0.55rem] tracking-[0.12em] text-inspect uppercase">replay</span>
                  ) : null}
                  <span className="font-mono tabular ml-auto text-[0.72rem] text-fg-muted">
                    {total ? `${doneCount}/${total}` : "—"}
                  </span>
                </span>
                <span className="mt-1.5 ml-5 block h-1 overflow-hidden rounded-full bg-hairline">
                  <motion.span
                    className="block h-full rounded-full"
                    style={{ background: member.color }}
                    initial={false}
                    animate={{ width: total ? `${(doneCount / total) * 100}%` : "0%" }}
                    transition={spring}
                  />
                </span>
                <span className="mt-1 ml-5 flex justify-between gap-2 text-[0.7rem] text-fg-faint">
                  <span className="truncate">{doing}</span>
                  <span className="shrink-0 font-mono">
                    {live ? (p?.sharing ? `seen ${ago(p.last_seen_at, now)}` : p?.last_seen_at ? `location off · ${ago(p.last_seen_at, now)}` : "not here yet") : ""}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

interface FeedItem {
  id: string;
  at: string;
  who: CrewInfo | null;
  name?: string;
  text: string;
  detail?: string;
  species?: string;
  tone: "neutral" | "done" | "help" | "message";
}

export function feedOf(
  workday: WorkdayDetail | null,
  tasks: ReadonlyMap<string, TaskStatus>,
  messages: ReadonlyMap<string, Message>,
  crew: CrewInfo[],
  patches: ReadonlyMap<string, PatchPoint>,
): FeedItem[] {
  if (!workday) return [];
  const byId = new Map(crew.map((c) => [c.id, c]));
  const stops = new Map(workday.plan?.routes.flatMap((r) => r.stops.map((s) => [s.patch_id, s] as const)) ?? []);
  const groupSize = (groupId: string | null) => crew.filter((c) => groupId && c.groupId === groupId).length;
  const items: FeedItem[] = [];
  for (const task of tasks.values()) {
    const lead = byId.get(task.volunteer_id) ?? null;
    const who = lead && lead.groupName && groupSize(lead.groupId) > 1 ? { ...lead, name: lead.groupName } : lead;
    const kind = patches.get(task.patch_id)?.species ?? "patch";
    if (task.started_at) items.push({ id: `${task.patch_id}:start`, at: task.started_at, who, text: `started on ${species(kind)}`, species: kind, tone: "neutral" });
    if (task.status === "done" && task.done_at) {
      const value = stops.get(task.patch_id)?.value_m2;
      items.push({
        id: `${task.patch_id}:done`,
        at: task.done_at,
        who,
        text: `finished ${species(kind)}`,
        detail: value ? `${formatNumber(value)} m² prevented` : undefined,
        species: kind,
        tone: "done",
      });
    }
    if (task.status === "skipped") items.push({ id: `${task.patch_id}:skip`, at: task.updated_at, who, text: `skipped ${species(kind)}`, species: kind, tone: "neutral" });
  }
  for (const message of messages.values()) {
    const who = byId.get(message.from_id) ?? null;
    const leader = message.from_id === workday.leader_id;
    const to = message.to_id ? byId.get(message.to_id)?.name : null;
    items.push({
      id: `msg:${message.id}`,
      at: message.at,
      who,
      name: leader && who ? `${who.name} (Lead Steward)` : undefined,
      text: leader ? `to ${to ?? "everyone"}: ${message.body}` : message.body,
      detail: message.kind === "found" ? "found something" : message.kind === "help" ? "asked for help" : undefined,
      tone: message.kind === "help" ? "help" : "message",
    });
  }
  if (workday.started_at) items.push({ id: "started", at: workday.started_at, who: null, text: "Workday started", tone: "neutral" });
  if (workday.ended_at) items.push({ id: "ended", at: workday.ended_at, who: null, text: "Workday ended", tone: "neutral" });
  return items.sort((a, b) => b.at.localeCompare(a.at)).slice(0, 80);
}

export function ActivityFeed({ items, onSelectMessage }: { items: FeedItem[]; onSelectMessage: (id: string) => void }) {
  const now = useNow(15_000);
  return (
    <section>
      <p className="eyebrow">Activity</p>
      {items.length ? (
        <ol className="mt-3 space-y-0.5">
          <AnimatePresence initial={false}>
            {items.map((item) => (
              <motion.li
                key={item.id}
                layout="position"
                initial={{ opacity: 0, y: -6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={spring}
                className="grid grid-cols-[0.75rem_1fr_auto] items-start gap-x-2.5 rounded-xl px-1 py-1.5 text-[0.78rem] leading-snug"
              >
                <span className="mt-[0.3rem] grid place-items-center">
                  {item.tone === "done" ? (
                    <span className="size-2 rounded-full bg-safe" />
                  ) : item.species ? (
                    <SpeciesDot species={item.species} className="size-2" />
                  ) : (
                    <span className={`size-2 rounded-full ${item.tone === "help" ? "bg-lanternfly" : "bg-fg-faint"}`} style={item.who && item.tone === "message" ? { background: item.who.color } : undefined} />
                  )}
                </span>
                {item.id.startsWith("msg:") ? (
                  <button type="button" onClick={() => onSelectMessage(item.id.slice(4))} className="min-w-0 text-left hover:text-fg">
                    <FeedText item={item} />
                  </button>
                ) : (
                  <span className="min-w-0">
                    <FeedText item={item} />
                  </span>
                )}
                <span className="font-mono text-[0.62rem] whitespace-nowrap text-fg-faint">{ago(item.at, now)}</span>
              </motion.li>
            ))}
          </AnimatePresence>
        </ol>
      ) : (
        <p className="mt-3 text-[0.78rem] text-fg-faint">Tasks and messages appear here as they happen.</p>
      )}
    </section>
  );
}

function FeedText({ item }: { item: FeedItem }) {
  return (
    <>
      {item.who ? <span className="font-medium">{item.name ?? item.who.name} </span> : null}
      <span className={item.tone === "neutral" ? "text-fg-muted" : ""}>{item.text}</span>
      {item.detail ? <span className={`block text-[0.68rem] ${item.tone === "done" ? "text-safe" : item.tone === "help" ? "text-lanternfly" : "text-fg-faint"}`}>{item.detail}</span> : null}
    </>
  );
}

const KIND: Record<MessageKind, { label: string; className: string } | null> = {
  text: null,
  status: { label: "Status", className: "bg-fg/[0.07] text-fg-muted" },
  found: { label: "Found", className: "bg-inspect/15 text-inspect" },
  help: { label: "Needs help", className: "bg-lanternfly/15 text-lanternfly" },
};

const QUICK_REPLIES = ["On my way!", "Thanks, noted it!", "Flag it and keep going", "Can you send a photo?"];

export function Inbox({
  workday,
  crew,
  messages,
  selectedId,
  onSelect,
  onShowOnMap,
  onSend,
  className,
}: {
  workday: WorkdayDetail;
  crew: CrewInfo[];
  messages: ReadonlyMap<string, Demo<Message>>;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onShowOnMap: (message: Message) => void;
  onSend: (toId: string | null, body: string) => Promise<void>;
  className?: string;
}) {
  const byId = new Map(crew.map((c) => [c.id, c]));
  const leader = workday.leader_id;
  const list = useMemo(() => [...messages.values()].sort((a, b) => a.at.localeCompare(b.at)), [messages]);
  const [to, setTo] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const open = workday.status === "live" || workday.status === "published";

  const lastFrom = [...list].reverse().find((m) => m.from_id !== leader)?.from_id ?? null;
  const target = to === "everyone" ? null : (to ?? (selectedId ? messages.get(selectedId)?.from_id : null) ?? lastFrom);
  const targetName = target ? (byId.get(target)?.name ?? target) : "everyone";

  useEffect(() => {
    const element = scroller.current;
    if (element) element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  }, [list.length]);

  const send = async (body: string) => {
    const text = body.trim();
    if (!text || sending) return;
    setSending(true);
    setError(null);
    try {
      await onSend(target === leader ? null : target, text);
      setDraft("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  };

  const unread = list.filter((m) => m.from_id !== leader && !m.read_by.includes(leader)).length;

  return (
    <section className={`flex min-h-0 flex-col ${className ?? ""}`}>
      <div className="flex items-baseline justify-between px-5 pt-4">
        <p className="eyebrow">Lead Steward Inbox</p>
        {unread ? <span className="font-mono text-[0.65rem] text-inspect">{unread} new</span> : null}
      </div>
      <div ref={scroller} className="no-scrollbar min-h-0 flex-1 overflow-y-auto px-4 pt-3 pb-2">
        {list.length ? (
          <ol className="space-y-2.5">
            {list.map((message) => {
              const mine = message.from_id === leader;
              const who = byId.get(message.from_id);
              const kind = KIND[message.kind];
              const selected = message.id === selectedId;
              return (
                <motion.li key={message.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={spring} className={mine ? "pl-10" : "pr-6"}>
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => onSelect(message.id)}
                    onKeyDown={(e) => e.key === "Enter" && onSelect(message.id)}
                    className={`rounded-2xl border px-3 py-2.5 text-[0.8rem] leading-snug transition-colors ${
                      mine ? "border-transparent bg-fg/[0.07]" : selected ? "border-hairline-strong bg-bg-raised/70" : "border-hairline bg-bg-raised/40"
                    }`}
                  >
                    <div className="flex items-center gap-2 text-[0.7rem]">
                      {!mine && !message.read_by.includes(leader) ? <span className="size-1.5 rounded-full bg-inspect" aria-label="unread" /> : null}
                      <span className="size-2 rounded-full" style={{ background: who?.color ?? "var(--fg-faint)" }} />
                      <span className="font-medium">{mine ? `${who?.name ?? "The lead steward"} (Lead Steward)` : (who?.name ?? message.from_id)}</span>
                      {kind ? <span className={`rounded-full px-1.5 font-mono text-[0.58rem] tracking-[0.1em] uppercase ${kind.className}`}>{kind.label}</span> : null}
                      <span className="ml-auto font-mono text-[0.62rem] text-fg-faint">{clockAt(onWorkdayClock(workday, message.at))}</span>
                    </div>
                    {message.body ? <p className="mt-1.5 text-pretty">{message.body}</p> : null}
                    {message.photo_url ? (
                      <img src={photoUrl(message.photo_url)} alt={`Photo from ${who?.name ?? "a volunteer"}`} className="mt-2 aspect-[4/3] w-full rounded-xl object-cover" loading="lazy" />
                    ) : null}
                    {message.lat !== null && message.lon !== null ? (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onShowOnMap(message);
                        }}
                        className="mt-2 inline-flex items-center gap-1 text-[0.7rem] text-fg-muted underline decoration-hairline-strong underline-offset-4 hover:text-fg"
                      >
                        Show on map
                      </button>
                    ) : null}
                  </div>
                </motion.li>
              );
            })}
          </ol>
        ) : (
          <p className="px-1 text-[0.78rem] leading-relaxed text-fg-faint">
            Messages from the crew regarding status updates, deviations from the plan, and calls for help appear here along with
            any corresponding photos.
          </p>
        )}
      </div>
      {open ? (
        <form
          className="border-t border-hairline px-4 pt-3 pb-4"
          onSubmit={(event) => {
            event.preventDefault();
            void send(draft);
          }}
        >
          <div className="flex items-center gap-2 text-[0.7rem] text-fg-muted">
            <label htmlFor="reply-to">To</label>
            <select
              id="reply-to"
              value={to ?? ""}
              onChange={(e) => setTo(e.target.value || null)}
              className="h-7 rounded-full border border-hairline bg-transparent px-2 text-[0.72rem] text-fg focus:outline-none"
            >
              <option value="">{target && to === null ? `${targetName} (replying)` : "Reply to sender"}</option>
              <option value="everyone">Everyone</option>
              {crew
                .filter((c) => c.id !== leader)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
            </select>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {QUICK_REPLIES.map((reply) => (
              <button
                key={reply}
                type="button"
                disabled={sending}
                onClick={() => void send(reply)}
                className="h-7 rounded-full border border-hairline px-2.5 text-[0.7rem] text-fg-muted transition-colors hover:border-hairline-strong hover:text-fg disabled:opacity-40"
              >
                {reply}
              </button>
            ))}
          </div>
          <div className="mt-2 flex items-end gap-2">
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void send(draft);
                }
              }}
              rows={1}
              placeholder={`Message ${targetName}`}
              aria-label={`Message ${targetName}`}
              className="max-h-28 min-h-10 flex-1 resize-none rounded-2xl border border-hairline bg-bg/40 px-3 py-2.5 text-[0.82rem] placeholder:text-fg-faint focus:border-hairline-strong focus:outline-none"
            />
            <button
              type="submit"
              disabled={!draft.trim() || sending}
              aria-label="Send"
              className="grid size-10 shrink-0 place-items-center rounded-full bg-fg text-bg transition-[transform,opacity] hover:scale-[1.04] active:scale-95 disabled:opacity-30 disabled:hover:scale-100"
            >
              {sending ? <span className="size-3.5 animate-spin rounded-full border-2 border-bg/30 border-t-bg" /> : "↑"}
            </button>
          </div>
          {error ? <p className="mt-1.5 text-[0.72rem] text-lanternfly">{error}</p> : null}
        </form>
      ) : null}
    </section>
  );
}

export function DaySummary({ workday }: { workday: WorkdayDetail }) {
  const summary = workday.summary;
  if (!summary) return null;
  const stats = [
    { label: "Tasks done", value: `${summary.tasks_done}/${summary.tasks_total}` },
    { label: "Person-minutes", value: formatNumber(summary.person_min_worked) },
    { label: "Walked", value: `${(summary.walk_m / 1000).toFixed(1)} km` },
    { label: "m² prevented", value: formatNumber(Math.round(preventedSoFar(summary).done)) },
  ];
  return (
    <section className="rounded-2xl border border-hairline p-4">
      <p className="eyebrow">The day, kept</p>
      <dl className="mt-3 grid grid-cols-2 gap-3">
        {stats.map((stat) => (
          <div key={stat.label}>
            <dt className="text-[0.68rem] text-fg-faint">{stat.label}</dt>
            <dd className="font-mono tabular text-[1.2rem] tracking-[-0.03em]">{stat.value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-[0.72rem] leading-relaxed text-fg-muted">
        Ended {workday.ended_by === "auto" ? "automatically a day after its planned end" : "by the lead steward"} at{" "}
        {clockAm(onWorkdayClock(workday, summary.ended_at))}.
      </p>
    </section>
  );
}
