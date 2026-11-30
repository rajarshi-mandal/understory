"use client";

import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from "react";
import { importApi, ImportError } from "@/lib/import/client";
import type { CommitSummary, ImportPhoto, ImportState, PlantGroup, Review } from "@/lib/import/types";
import type { useImport } from "@/lib/import/use-import";
import { formatDate, formatDays } from "@/lib/format";
import { speciesInfo } from "@/lib/species";
import { GroupCard, type CardAction } from "./GroupCard";
import { Lightbox } from "./Lightbox";
import { SpeciesPicker } from "./SpeciesPicker";

type Session = ReturnType<typeof useImport>;

const spring = { type: "spring", duration: 0.45, bounce: 0.1 } as const;

const captureOrder = (a: PlantGroup, b: PlantGroup) =>
  (a.start === null ? 1 : 0) - (b.start === null ? 1 : 0) ||
  (a.start && b.start ? (a.start < b.start ? -1 : a.start > b.start ? 1 : 0) : 0) ||
  a.ordinal - b.ordinal;

function reconcile(order: string[], groups: PlantGroup[], anchor: string | null): string[] {
  const ids = new Set(groups.map((g) => g.id));
  const kept = order.filter((id) => ids.has(id));
  const known = new Set(kept);
  const fresh = groups.filter((g) => !known.has(g.id)).sort(captureOrder).map((g) => g.id);
  if (!fresh.length) return kept.length === order.length ? order : kept;
  const at = anchor ? kept.indexOf(anchor) : -1;
  return at < 0 ? [...kept, ...fresh] : [...kept.slice(0, at + 1), ...fresh, ...kept.slice(at + 1)];
}

function reviewed(group: PlantGroup, body: { label?: string; unsure?: boolean; clear?: boolean }): Review | null {
  if (body.clear) return null;
  const suggested = group.suggestion?.top[0]?.species ?? null;
  const at = new Date().toISOString();
  if (body.unsure) return { status: "unsure", label: null, label_source: "unsure", suggested, reviewed_at: at };
  const label = body.label!;
  if (!suggested) return { status: "labeled", label, label_source: "steward_labeled", suggested, reviewed_at: at };
  return label === suggested
    ? { status: "confirmed", label, label_source: "steward_confirmed", suggested, reviewed_at: at }
    : { status: "corrected", label, label_source: "steward_corrected", suggested, reviewed_at: at };
}

function defaultSplit(photos: ImportPhoto[]): number {
  let best = Math.ceil(photos.length / 2);
  let longest = -1;
  for (let i = 1; i < photos.length; i++) {
    const a = photos[i - 1].taken;
    const b = photos[i].taken;
    if (!a || !b) continue;
    const gap = Date.parse(b) - Date.parse(a);
    if (gap > longest) {
      longest = gap;
      best = i;
    }
  }
  return best;
}

function minutes(seconds: number) {
  return seconds < 90 ? `${Math.max(5, Math.round(seconds / 5) * 5)} s` : `${Math.round(seconds / 60)} min`;
}

interface Toast {
  message: string;
  action?: { label: string; run: () => void };
}

const MODEL_NAMES: Record<string, string> = { lora: "BioCLIP 2 teacher and LoRA fine-tuned" };

function ModelLine({ state, onRetry }: { state: ImportState; onRetry: () => void }) {
  const { stage, progress, vision } = state;
  const model = state.model ?? vision.model;
  const unavailable = vision.state === "off" || vision.state === "failed" || Boolean(vision.error);
  if (stage === "classifying" && !unavailable) {
    const share = progress.ready ? progress.classified / progress.ready : 0;
    return (
      <div className="flex items-center gap-3 text-[0.75rem] text-fg-muted">
        <span className="relative flex size-2">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-accent opacity-60" />
          <span className="relative inline-flex size-2 rounded-full bg-accent" />
        </span>
        <span>
          {vision.state === "starting" ? "Loading the vision model" : "Suggesting species"} · {progress.classified} of{" "}
          {progress.ready} photos{progress.eta_s ? ` · about ${minutes(progress.eta_s)} left` : ""}
        </span>
        <span className="h-1 w-24 overflow-hidden rounded-full bg-fg/[0.08]">
          <motion.span className="block h-full bg-accent" animate={{ width: `${Math.round(share * 100)}%` }} />
        </span>
      </div>
    );
  }
  if (unavailable && progress.classified < progress.ready) {
    return (
      <p className="text-[0.75rem] text-fg-muted">
        <span className="mr-2 inline-block size-2 rounded-full bg-inspect align-[0.05em]" aria-hidden="true" />
        {vision.state === "off" ? (
          "Species suggestions are turned off on the public site."
        ) : (
          <>
            Suggestions unavailable{vision.error || vision.message ? `: ${vision.error ?? vision.message}` : ""}. Label plants
            with <kbd className="font-mono">/</kbd>.{" "}
            <button type="button" onClick={onRetry} className="underline decoration-hairline-strong underline-offset-2 hover:text-fg">
              Retry
            </button>
          </>
        )}
      </p>
    );
  }
  if (!model) return null;
  return <p className="font-mono text-[0.64rem] tracking-[0.04em] text-fg-faint">{MODEL_NAMES[model.name] ?? model.label}</p>;
}

const INVASIVE_GROUPS = new Set(["target", "invasive_other"]);

function CommitDialog({
  state,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  state: ImportState;
  busy: boolean;
  error: string | null;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const mapped = new Set(
    state.groups
      .filter((g) => g.review?.label && INVASIVE_GROUPS.has(speciesInfo(g.review.label).group))
      .map((g) => g.plant_id),
  ).size;
  const photos = state.groups.reduce((n, g) => n + g.photo_ids.length, 0);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      else if (event.key === "Enter" && !busy) onConfirm();
      else return;
      event.preventDefault();
      event.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [busy, onClose, onConfirm]);
  return (
    <motion.div
      className="fixed inset-0 z-[80] grid place-items-center bg-bg/40 px-3 backdrop-blur-[3px]"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onMouseDown={onClose}
    >
      <motion.div
        role="dialog"
        aria-label="Commit the review"
        initial={{ y: 12, scale: 0.98 }}
        animate={{ y: 0, scale: 1 }}
        className="glass w-full max-w-[28rem] rounded-[1.5rem] p-6"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <h2 className="font-display text-[1.8rem] leading-[1.02] tracking-[-0.03em]">
          Adding {mapped} invasive plant{mapped === 1 ? "" : "s"} to map
        </h2>
        <p className="mt-4 text-[0.85rem] leading-relaxed text-fg-muted">
          Every plant you labeled as an invasive becomes a patch on the map. All {photos} of these photos also go to the
          vision pipeline to improve the model.
        </p>
        {error ? <p className="mt-4 rounded-xl border border-lanternfly/40 px-3 py-2 text-[0.8rem] text-fg-muted">{error}</p> : null}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" onClick={onClose} className="h-10 rounded-full border border-hairline-strong px-4 text-[0.85rem]">
            Keep reviewing
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="h-10 rounded-full bg-accent px-5 text-[0.85rem] font-medium text-accent-fg disabled:opacity-60"
          >
            {busy ? "Committing…" : "Commit"}
          </button>
        </div>
      </motion.div>
    </motion.div>
  );
}

interface Counts {
  total: number;
  reviewed: number;
  confirmed: number;
  corrected: number;
  labeled: number;
  unsure: number;
}

function ProgressBar({ counts }: { counts: Counts }) {
  const parts: [number, string, string][] = [
    [counts.confirmed, "bg-accent", "confirmed"],
    [counts.corrected + counts.labeled, "bg-bittersweet", "corrected"],
    [counts.unsure, "bg-inspect", "unsure"],
  ];
  return (
    <div
      className="flex h-2 overflow-hidden rounded-full bg-fg/[0.08]"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={counts.total}
      aria-valuenow={counts.reviewed}
      aria-label="Plants reviewed"
    >
      {parts.map(([n, tone, label]) => (
        <motion.div
          key={label}
          className={`h-full ${tone}`}
          initial={false}
          animate={{ width: counts.total ? `${(n / counts.total) * 100}%` : 0 }}
          transition={{ type: "spring", duration: 0.5, bounce: 0 }}
        />
      ))}
    </div>
  );
}

const SHORTCUTS: [string, string][] = [
  ["↵", "accept"],
  ["1–3", "pick"],
  ["/", "species"],
  ["U", "unsure"],
  ["S", "split"],
  ["← →", "move"],
  ["space", "photos"],
];

export function ReviewBoard({
  importId,
  session,
  focusId,
  onFocus,
  onCommitted,
  onNew,
}: {
  importId: string;
  session: Session;
  focusId: string | null;
  onFocus: (id: string | null) => void;
  onCommitted: (summary: CommitSummary) => void;
  onNew: () => void;
}) {
  const { state, edit } = session;
  const groups = useMemo(() => state?.groups ?? [], [state?.groups]);
  const byId = useMemo(() => new Map(groups.map((g) => [g.id, g])), [groups]);
  const photosById = useMemo(() => new Map((state?.photos ?? []).map((p) => [p.id, p])), [state?.photos]);
  const byCapture = useMemo(() => [...groups].sort(captureOrder), [groups]);
  const takenOn = useMemo(() => groups.flatMap((g) => (g.start_local ? [g.start_local.slice(0, 10)] : [])), [groups]);

  const [snapshot, setSnapshot] = useState<string[] | null>(null);
  const [split, setSplit] = useState<{ groupId: string; at: number } | null>(null);
  const [picker, setPicker] = useState<string | null>(null);
  const [lightbox, setLightbox] = useState<{ groupId: string; index: number } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [commitError, setCommitError] = useState<string | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);
  const grid = useRef<HTMLUListElement>(null);

  const order = useMemo(() => (snapshot ? reconcile(snapshot, groups, null) : byCapture.map((g) => g.id)), [snapshot, groups, byCapture]);
  const freeze = () => {
    if (!snapshot) setSnapshot(order);
  };
  const counts: Counts = useMemo(() => {
    const c = { total: groups.length, reviewed: 0, confirmed: 0, corrected: 0, labeled: 0, unsure: 0 };
    for (const g of groups) {
      if (!g.review) continue;
      c.reviewed++;
      c[g.review.status]++;
    }
    return c;
  }, [groups]);

  const visible = useMemo(() => order.map((id) => byId.get(id)).filter((g): g is PlantGroup => !!g), [order, byId]);

  useEffect(() => {
    if (focusId && byId.has(focusId)) return;
    const first = order.map((id) => byId.get(id)).find((g) => g && !g.review) ?? byId.get(order[0]);
    if (first) onFocus(first.id);
  }, [focusId, order, byId, onFocus]);

  useEffect(() => {
    if (!focusId) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    grid.current
      ?.querySelector(`[data-group-id="${focusId}"]`)
      ?.scrollIntoView({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [focusId]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), toast.action ? 7000 : 4000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const fail = useCallback((e: unknown) => {
    setToast({ message: e instanceof ImportError ? e.message : "That didn’t work. Try again." });
  }, []);

  const nextAfter = useCallback(
    (fromId: string) => {
      const start = order.indexOf(fromId);
      for (let k = 1; k <= order.length; k++) {
        const id = order[(start + k) % order.length];
        const g = byId.get(id);
        if (g && !g.review && id !== fromId) return id;
      }
      return null;
    },
    [order, byId],
  );

  const sendReview = useCallback(
    (group: PlantGroup, body: { label?: string; unsure?: boolean; clear?: boolean }) => {
      const review = reviewed(group, body);
      edit(
        (gs) => gs.map((g) => (g.id === group.id ? { ...g, review } : g)),
        () => importApi.review(importId, group.id, body),
      ).catch(fail);
      if (!body.clear) {
        const next = nextAfter(group.id);
        if (next) onFocus(next);
      }
    },
    [edit, importId, fail, nextAfter, onFocus],
  );

  const photosOf = useCallback(
    (group: PlantGroup) => group.photo_ids.map((id) => photosById.get(id)).filter((p): p is ImportPhoto => !!p),
    [photosById],
  );

  const handle = (groupId: string, action: CardAction) => {
    const group = byId.get(groupId);
    if (!group) return;
    if (action.type !== "splitAt" && action.type !== "splitConfirm" && action.type !== "splitCancel") setSplit(null);
    if (!["focus", "photo", "search", "split", "splitAt", "splitCancel"].includes(action.type)) freeze();
    switch (action.type) {
      case "focus":
        onFocus(groupId);
        return;
      case "accept":
        onFocus(groupId);
        if (group.suggestion) sendReview(group, { label: group.suggestion.top[0].species });
        else setPicker(groupId);
        return;
      case "pick":
        onFocus(groupId);
        sendReview(group, { label: action.species });
        return;
      case "search":
        onFocus(groupId);
        setPicker(groupId);
        return;
      case "unsure":
        onFocus(groupId);
        sendReview(group, { unsure: true });
        return;
      case "clear":
        onFocus(groupId);
        if (group.review) sendReview(group, { clear: true });
        return;
      case "split": {
        onFocus(groupId);
        const photos = photosOf(group);
        if (photos.length < 2) setToast({ message: `#${group.number} has one photo: nothing to split.` });
        else setSplit({ groupId, at: defaultSplit(photos) });
        return;
      }
      case "splitAt":
        setSplit({ groupId, at: action.at });
        return;
      case "splitCancel":
        setSplit(null);
        return;
      case "splitConfirm": {
        const at = split?.groupId === groupId ? split.at : null;
        setSplit(null);
        if (at === null) return;
        const moving = group.photo_ids.slice(at);
        const frozen = snapshot ?? order;
        edit((gs) => gs, () => importApi.split(importId, groupId, moving))
          .then((reply) => {
            const fresh = reply.groups.find((g) => !byId.has(g.id));
            setSnapshot((current) => reconcile(current ?? frozen, reply.groups, groupId));
            setToast({ message: `Split #${group.number}: the last ${moving.length} photo${moving.length === 1 ? "" : "s"} are now #${fresh?.number ?? "?"}.` });
          })
          .catch(fail);
        return;
      }
      case "merge": {
        const index = byCapture.findIndex((g) => g.id === groupId);
        const previous = index > 0 ? byCapture[index - 1] : null;
        if (!previous) {
          setToast({ message: "This is the first plant of the import: nothing before it to merge with." });
          return;
        }
        const absorbed = [...group.photo_ids];
        edit((gs) => gs, () => importApi.merge(importId, groupId))
          .then(() => {
            onFocus(previous.id);
            setToast({
              message: `Merged #${group.number} into #${previous.number}.`,
              action: {
                label: "Undo",
                run: () => {
                  edit((gs) => gs, () => importApi.split(importId, previous.id, absorbed))
                    .then((reply) => setSnapshot((current) => reconcile(current ?? order, reply.groups, previous.id)))
                    .catch(fail);
                },
              },
            });
          })
          .catch(fail);
        return;
      }
      case "link":
        edit((gs) => gs, () => importApi.link(importId, groupId, action.plantId)).catch(fail);
        return;
      case "photo":
        onFocus(groupId);
        setLightbox({ groupId, index: action.index });
        return;
      case "session":
        edit(
          (gs) => gs.map((g) => (g.id === groupId ? { ...g, session: action.session } : g)),
          () => importApi.condition(importId, groupId, { session: action.session }),
        ).catch(fail);
        return;
    }
  };
  const handler = useRef(handle);
  useLayoutEffect(() => {
    handler.current = handle;
  });
  const onAction = useCallback((groupId: string, action: CardAction) => handler.current(groupId, action), []);

  const columns = () => {
    const template = grid.current ? getComputedStyle(grid.current).gridTemplateColumns : "";
    return Math.max(1, template.split(" ").filter(Boolean).length);
  };

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
    if (picker || lightbox || confirming) return;
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
    if (target?.closest("button, a") && (event.key === "Enter" || event.key === " ")) return;
    const ids = visible.map((g) => g.id);
    const index = focusId ? ids.indexOf(focusId) : -1;
    const group = focusId ? byId.get(focusId) : undefined;
    const move = (delta: number) => {
      if (!ids.length) return;
      const next = Math.min(ids.length - 1, Math.max(0, (index < 0 ? 0 : index) + delta));
      onFocus(ids[next]);
    };
    if (split && group && split.groupId === group.id) {
      const n = group.photo_ids.length;
      if (event.key === "ArrowLeft") setSplit({ ...split, at: Math.max(1, split.at - 1) });
      else if (event.key === "ArrowRight") setSplit({ ...split, at: Math.min(n - 1, split.at + 1) });
      else if (event.key === "Enter") handle(group.id, { type: "splitConfirm" });
      else if (event.key === "Escape") setSplit(null);
      else return;
      event.preventDefault();
      return;
    }
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
    switch (key) {
      case "Enter":
        if (group) handle(group.id, { type: "accept" });
        break;
      case "1":
      case "2":
      case "3": {
        const pick = group?.suggestion?.top[Number(key) - 1];
        if (group && pick) handle(group.id, { type: "pick", species: pick.species });
        break;
      }
      case "/":
        if (group) handle(group.id, { type: "search" });
        break;
      case "u":
        if (group) handle(group.id, { type: "unsure" });
        break;
      case "s":
        if (group) handle(group.id, { type: "split" });
        break;
      case "m":
        if (group) handle(group.id, { type: "merge" });
        break;
      case "Backspace":
      case "Delete":
        if (group) handle(group.id, { type: "clear" });
        break;
      case " ":
        if (group) handle(group.id, { type: "photo", index: 0 });
        break;
      case "ArrowRight":
      case "j":
        move(1);
        break;
      case "ArrowLeft":
      case "k":
        move(-1);
        break;
      case "ArrowDown":
        move(columns());
        break;
      case "ArrowUp":
        move(-columns());
        break;
      case "Escape":
        setSplit(null);
        break;
      default:
        return;
    }
    event.preventDefault();
  });
  useEffect(() => {
    const listener = (event: KeyboardEvent) => onKey(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  const commit = async () => {
    setCommitting(true);
    setCommitError(null);
    try {
      const summary = await importApi.commit(importId);
      setConfirming(false);
      await session.refresh();
      onCommitted(summary);
    } catch (e) {
      setCommitError(e instanceof ImportError ? `${e.message}${e.problems.length ? `: ${e.problems.slice(0, 3).join("; ")}` : ""}` : "The commit failed.");
    } finally {
      setCommitting(false);
    }
  };

  if (!state) {
    return (
      <div className="grid flex-1 place-items-center">
        <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading the import</p>
      </div>
    );
  }

  const remaining = counts.total - counts.reviewed;
  const committedFresh = state.commit && state.commit.version === state.version;
  const pickerGroup = picker ? byId.get(picker) : undefined;
  const lightboxGroup = lightbox ? byId.get(lightbox.groupId) : undefined;
  const processing = state.stage === "receiving" || state.stage === "decoding" || state.stage === "grouping";

  return (
    <>
      <header className="shrink-0 border-b border-hairline px-4 pt-4 pb-3.5 sm:px-6 sm:pt-5">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="truncate font-mono text-[0.72rem] text-fg-muted">
              Review {state.progress.photos} photos taken on {takenOn.length ? formatDays(takenOn) : formatDate(state.created_at)}
              {state.progress.duplicates ? ` (${state.progress.duplicates} already imported)` : ""}
            </p>
            <h2 className="font-display mt-1.5 line-clamp-2 text-[1.45rem] leading-[1.05] tracking-[-0.03em] sm:truncate sm:text-[1.9rem] sm:leading-none">
              {state.name}
            </h2>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={onNew}
              className="hidden h-10 rounded-full border border-hairline-strong px-4 text-[0.82rem] transition-colors hover:bg-fg/[0.05] sm:block"
            >
              New import
            </button>
            {committedFresh && state.commit ? (
              <button
                type="button"
                onClick={() => onCommitted(state.commit!)}
                className="h-10 rounded-full bg-accent px-4 text-[0.85rem] font-medium text-accent-fg"
              >
                View on map
              </button>
            ) : (
              <button
                type="button"
                disabled={remaining > 0 || counts.total === 0}
                onClick={() => setConfirming(true)}
                className="h-10 rounded-full bg-accent px-4 text-[0.85rem] font-medium text-accent-fg transition-opacity disabled:cursor-not-allowed disabled:bg-fg/[0.08] disabled:text-fg-muted"
              >
                {remaining > 0 ? `${remaining} to review` : state.commit ? "Commit changes" : `Commit ${counts.total} plants`}
              </button>
            )}
          </div>
        </div>

        <div className="mt-4">
          <ProgressBar counts={counts} />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
            <p className="text-[0.8rem]">
              <span className="font-mono tabular">{counts.reviewed}</span>
              <span className="text-fg-muted"> of {counts.total} plants reviewed</span>
              {counts.corrected + counts.labeled || counts.unsure ? (
                <span className="text-fg-faint">
                  {" "}
                  (
                  {[
                    counts.corrected + counts.labeled ? `${counts.corrected + counts.labeled} corrected` : null,
                    counts.unsure ? `${counts.unsure} unsure` : null,
                  ]
                    .filter(Boolean)
                    .join(", ")}
                  )
                </span>
              ) : null}
            </p>
          </div>
          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5">
            <ModelLine state={state} onRetry={() => importApi.retry(importId).then(() => session.refresh()).catch(fail)} />
            <p className="text-[0.72rem] text-fg-faint">
              <span className="mr-1.5 inline-block size-1.5 rounded-full bg-safe align-[0.1em]" aria-hidden="true" />
              Every plant label is manually reviewed by a Lead Steward for accuracy.
            </p>
          </div>
        </div>
      </header>

      <div className="no-scrollbar relative min-h-0 flex-1 overflow-y-auto">
        {(processing || state.stage === "classifying") && !groups.length ? (
          <div className="grid h-full place-items-center p-8 text-center">
            <div className="max-w-sm">
              <p className="font-display text-[1.6rem] tracking-[-0.02em]">
                {state.stage === "classifying"
                  ? state.vision.state === "starting" || state.progress.classified === 0
                    ? "Waking the vision model"
                    : "Grouping photos into plants"
                  : state.stage === "grouping"
                    ? "Grouping photos into plants"
                    : "Reading the photos"}
              </p>
              <p className="mt-2 font-mono text-[0.75rem] text-fg-muted">
                {state.stage === "classifying"
                  ? `${state.progress.classified} of ${state.progress.ready} photos seen by the model`
                  : `${state.progress.decoded} of ${state.progress.photos} read · time, GPS, exposure`}
              </p>
              <p className="mt-3 text-[0.8rem] leading-relaxed text-fg-faint">
                {state.stage === "classifying"
                  ? "Plants appear here as soon as their photos are classified; the first ones take longest while the model loads."
                  : "Every photo's capture time, location, and camera are read first, so each photographer's walk can be followed in order."}
              </p>
            </div>
          </div>
        ) : !groups.length ? (
          <div className="grid h-full place-items-center p-8 text-center">
            <div className="max-w-sm">
              <p className="font-display text-[1.6rem] tracking-[-0.02em]">Nothing to review</p>
              <p className="mt-2 text-[0.85rem] text-fg-muted">
                {state.progress.duplicates
                  ? `All ${state.progress.duplicates} photos were already imported earlier.`
                  : "None of the files could be read as photos."}
              </p>
              <button type="button" onClick={onNew} className="mt-5 h-10 rounded-full bg-fg px-5 text-[0.85rem] text-bg">
                Import other photos
              </button>
            </div>
          </div>
        ) : (
          <LayoutGroup>
            <ul
              ref={grid}
              className="grid grid-cols-1 gap-3 p-3 sm:grid-cols-[repeat(auto-fill,minmax(17.5rem,1fr))] sm:gap-4 sm:p-5"
              aria-label="Plants to review"
            >
              {visible.map((group) => {
                return (
                  <motion.li key={group.id} layout="position" transition={spring} className="flex">
                    <div className="flex w-full">
                      <GroupCard
                        group={group}
                        photos={photosOf(group)}
                        focused={group.id === focusId}
                        split={split?.groupId === group.id ? split.at : null}
                        onAction={onAction}
                      />
                    </div>
                  </motion.li>
                );
              })}
            </ul>
          </LayoutGroup>
        )}
        {groups.length && remaining === 0 && !committedFresh ? (
          <div className="px-5 pb-8 text-center">
            <p className="font-display text-[1.35rem] tracking-[-0.02em]">Every plant reviewed.</p>
            <button
              type="button"
              onClick={() => setConfirming(true)}
              className="mt-3 h-10 rounded-full bg-accent px-5 text-[0.85rem] font-medium text-accent-fg"
            >
              Commit {counts.total} plants
            </button>
          </div>
        ) : null}
      </div>

      <footer className="hidden shrink-0 items-center justify-center gap-3 border-t border-hairline px-4 py-2 lg:flex">
        {SHORTCUTS.map(([key, label]) => (
          <span key={label} className="flex items-center gap-1.5 text-[0.7rem] text-fg-faint">
            <kbd className="rounded-[5px] border border-hairline-strong px-1.5 py-px font-mono text-[0.62rem] text-fg-muted">{key}</kbd>
            {label}
          </span>
        ))}
      </footer>

      <AnimatePresence>
        {toast ? (
          <motion.div
            key={toast.message}
            role="status"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            className="absolute bottom-14 left-1/2 z-10 flex -translate-x-1/2 items-center gap-3 rounded-full bg-fg py-2 pr-2 pl-4 text-[0.8rem] text-bg shadow-[0_18px_40px_-18px_rgb(var(--shadow-rgb)/0.8)]"
          >
            <span>{toast.message}</span>
            {toast.action ? (
              <button
                type="button"
                onClick={() => {
                  toast.action!.run();
                  setToast(null);
                }}
                className="h-7 rounded-full bg-bg/15 px-3 font-medium"
              >
                {toast.action.label}
              </button>
            ) : (
              <span className="w-2" />
            )}
          </motion.div>
        ) : null}
      </AnimatePresence>

      <AnimatePresence>
        {pickerGroup ? (
          <SpeciesPicker
            key="picker"
            plantNumber={pickerGroup.number}
            suggestion={pickerGroup.suggestion}
            onSelect={(species) => {
              setPicker(null);
              sendReview(pickerGroup, { label: species });
            }}
            onClose={() => setPicker(null)}
          />
        ) : null}
        {lightbox && lightboxGroup ? (
          <Lightbox
            key="lightbox"
            importId={importId}
            photos={photosOf(lightboxGroup)}
            index={lightbox.index}
            onIndex={(index) => setLightbox({ ...lightbox, index })}
            onClose={() => setLightbox(null)}
          />
        ) : null}
        {confirming ? (
          <CommitDialog
            key="commit"
            state={state}
            busy={committing}
            error={commitError}
            onConfirm={commit}
            onClose={() => {
              setConfirming(false);
              setCommitError(null);
            }}
          />
        ) : null}
      </AnimatePresence>
    </>
  );
}
