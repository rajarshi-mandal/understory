"use client";

import Image from "next/image";
import { AnimatePresence, motion } from "motion/react";
import { memo, useEffect, useRef, useState } from "react";
import { DecisionBadge } from "@/components/ui/DecisionBadge";
import { SpeciesDot } from "@/components/ui/Species";
import { apiImage } from "@/lib/import/client";
import { decisionNote, suggestionVerdict } from "@/lib/import/decision";
import type { GroupFlag, ImportPhoto, PlantGroup } from "@/lib/import/types";
import { speciesInfo } from "@/lib/species";

export type CardAction =
  | { type: "focus" }
  | { type: "accept" }
  | { type: "pick"; species: string }
  | { type: "search" }
  | { type: "unsure" }
  | { type: "clear" }
  | { type: "split" }
  | { type: "splitAt"; at: number }
  | { type: "splitConfirm" }
  | { type: "splitCancel" }
  | { type: "merge" }
  | { type: "link"; plantId: string | null }
  | { type: "photo"; index: number }
  | { type: "session"; session: string };

const FLAGS: Record<GroupFlag, { label: string; title: string }> = {
  no_gps: { label: "No GPS", title: "No photo has a location: grouped by time only. Check the grouping." },
  partial_gps: { label: "Some GPS", title: "Some photos have no location; they were grouped by time." },
  approx_location: { label: "≈ location", title: "Placed at a photo taken moments before or after." },
  no_time: { label: "No time", title: "No capture time in the photo, so it stands alone." },
  outside_properties: { label: "Off property", title: "Outside every conservation property (and its 25 m buffer)." },
  wide_spread: { label: "Spread out", title: "The photos’ GPS fixes are far apart: two plants? Press S to split." },
  label_conflict: { label: "Conflict", title: "Another visit of this plant has a different species." },
};

const timeOf = (iso: string | null) =>
  iso ? new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/New_York" }) : null;

const percent = (p: number) => (p >= 0.995 ? ">99%" : p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);

function Stamp({ group }: { group: PlantGroup }) {
  const review = group.review!;
  const tone =
    review.status === "unsure"
      ? "bg-inspect text-ink"
      : review.status === "corrected"
        ? "bg-bittersweet text-white"
        : "bg-accent text-accent-fg";
  const text = { confirmed: "Confirmed", corrected: "Corrected", labeled: "Labeled", unsure: "Unsure" }[review.status];
  return (
    <motion.span
      initial={{ scale: 1.6, opacity: 0, rotate: -8 }}
      animate={{ scale: 1, opacity: 1, rotate: -3 }}
      transition={{ type: "spring", duration: 0.45, bounce: 0.4 }}
      className={`inline-flex h-7 items-center gap-1.5 rounded-full px-3 font-mono text-[0.66rem] font-medium tracking-[0.12em] uppercase shadow-[0_6px_18px_-6px_rgb(var(--shadow-rgb)/0.6)] ${tone}`}
    >
      <span aria-hidden="true">{review.status === "unsure" ? "?" : review.status === "corrected" ? "✎" : "✓"}</span>
      {text}
    </motion.span>
  );
}

function Key({ children }: { children: React.ReactNode }) {
  return (
    <kbd className="inline-grid h-[1.15rem] min-w-[1.15rem] place-items-center rounded-[5px] border border-hairline-strong px-1 font-mono text-[0.6rem] leading-none text-fg-muted">
      {children}
    </kbd>
  );
}

function Thumb({ photo, className = "relative", sizes }: { photo: ImportPhoto; className?: string; sizes: string }) {
  return (
    <div className={`overflow-hidden bg-bg-sunken ${className}`}>
      {photo.thumb ? <Image src={apiImage(photo.thumb)} alt="" fill sizes={sizes} unoptimized className="object-cover" /> : null}
    </div>
  );
}

function SplitStrip({ photos, at, onAt }: { photos: ImportPhoto[]; at: number; onAt: (at: number) => void }) {
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    strip.current
      ?.querySelector(`[data-split="${at}"]`)
      ?.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
  }, [at]);
  return (
    <div ref={strip} className="flex h-full items-stretch gap-1 overflow-x-auto bg-bg-sunken p-2 no-scrollbar">
      {photos.map((photo, i) => (
        <div key={photo.id} className="flex shrink-0 items-stretch">
          {i > 0 ? (
            <button
              type="button"
              aria-label={`Split before photo ${i + 1}`}
              data-split={i}
              onClick={() => onAt(i)}
              className="group/split relative w-3"
            >
              <span
                className={`absolute inset-y-0 left-1/2 w-[3px] -translate-x-1/2 rounded-full transition-colors ${
                  i === at ? "bg-lanternfly" : "bg-transparent group-hover/split:bg-hairline-strong"
                }`}
              />
            </button>
          ) : null}
          <div className={`relative w-24 overflow-hidden rounded-lg transition-opacity ${i >= at ? "opacity-100 ring-2 ring-lanternfly/70" : "opacity-60"}`}>
            <Thumb photo={photo} className="absolute inset-0" sizes="96px" />
          </div>
        </div>
      ))}
    </div>
  );
}

type CardProps = Parameters<typeof Card>[0];

const sameItems = <T,>(a: readonly T[], b: readonly T[]) => a.length === b.length && a.every((item, i) => item === b[i]);

function unchanged(previous: CardProps, next: CardProps) {
  return (
    previous.group === next.group &&
    previous.focused === next.focused &&
    previous.split === next.split &&
    previous.onAction === next.onAction &&
    sameItems(previous.photos, next.photos)
  );
}

function Card({
  group,
  photos,
  focused,
  split,
  onAction,
}: {
  group: PlantGroup;
  photos: ImportPhoto[];
  focused: boolean;
  split: number | null;
  onAction: (groupId: string, action: CardAction) => void;
}) {
  const [hero, setHero] = useState(0);
  const [hintOpen, setHintOpen] = useState(false);
  const act = (action: CardAction) => onAction(group.id, action);
  const press = (action: CardAction) => (event: React.MouseEvent) => {
    event.stopPropagation();
    act(action);
  };
  const suggestion = group.suggestion;
  const review = group.review;
  const top = suggestion?.top ?? [];
  const lead = top[0] ? speciesInfo(top[0].species) : null;
  const decision = suggestion ? suggestionVerdict(suggestion) : null;
  const shown = photos[Math.min(hero, photos.length - 1)];
  const when = timeOf(group.start_local);
  const reviewedLabel = review?.label ? speciesInfo(review.label) : null;
  const linked = group.plant_id !== group.own_plant_id;
  const hint = group.link_suggestion;

  return (
    <article
      data-group-id={group.id}
      aria-label={`Plant ${group.number}${lead ? `, suggested ${lead.label}` : ""}${review ? `, ${review.status}` : ""}`}
      aria-current={focused ? "true" : undefined}
      onClick={() => act({ type: "focus" })}
      className={`group/card relative flex w-full min-w-0 flex-col overflow-hidden rounded-[1.3rem] border bg-bg-raised/80 transition-[box-shadow,border-color,opacity,transform] duration-300 ease-[var(--ease-out-quint)] ${
        focused
          ? "z-[1] border-transparent shadow-[0_0_0_2px_var(--fg),0_22px_48px_-24px_rgb(var(--shadow-rgb)/0.75)]"
          : "border-hairline hover:border-hairline-strong"
      } ${review && !focused ? "opacity-[0.78]" : ""}`}
    >
      <div className="relative aspect-[4/3] overflow-hidden bg-bg-sunken">
        {split !== null ? (
          <SplitStrip photos={photos} at={split} onAt={(at) => act({ type: "splitAt", at })} />
        ) : shown ? (
          <button
            type="button"
            className="absolute inset-0 cursor-zoom-in"
            onClick={(event) => {
              event.stopPropagation();
              act({ type: "photo", index: Math.min(hero, photos.length - 1) });
            }}
            aria-label="Open the photos"
          >
            <Thumb photo={shown} className="absolute inset-0" sizes="(min-width: 768px) 360px, 92vw" />
          </button>
        ) : null}

        {split === null ? (
          <>
            <div className="pointer-events-none absolute inset-x-0 top-0 flex items-start justify-end p-2.5">
              <AnimatePresence mode="popLayout">
                {review ? (
                  <Stamp key="stamp" group={group} />
                ) : decision && decision !== "uncalibrated" ? (
                  <motion.span key="decision" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
                    <DecisionBadge action={decision} className="shadow-[0_6px_18px_-8px_rgb(var(--shadow-rgb)/0.7)]" />
                  </motion.span>
                ) : decision === "uncalibrated" ? (
                  <span className="glass inline-flex h-6 items-center rounded-full px-2.5 font-mono text-[0.62rem] tracking-[0.1em] text-fg-muted uppercase">
                    Uncalibrated
                  </span>
                ) : null}
              </AnimatePresence>
            </div>
            {photos.length > 1 ? (
              <div className="absolute inset-x-0 bottom-0 flex gap-1 bg-gradient-to-t from-black/45 to-transparent p-2 pt-6">
                {photos.slice(0, 6).map((photo, i) => (
                  <button
                    key={photo.id}
                    type="button"
                    aria-label={`Photo ${i + 1}`}
                    onMouseEnter={() => setHero(i)}
                    onFocus={() => setHero(i)}
                    onClick={(event) => {
                      event.stopPropagation();
                      act({ type: "photo", index: i });
                    }}
                    className={`relative h-9 w-12 overflow-hidden rounded-md ring-1 transition ${
                      i === hero ? "ring-2 ring-white" : "ring-white/40 opacity-80 hover:opacity-100"
                    }`}
                  >
                    <Thumb photo={photo} className="absolute inset-0" sizes="48px" />
                  </button>
                ))}
                {photos.length > 6 ? (
                  <span className="grid h-9 w-9 place-items-center rounded-md bg-black/40 font-mono text-[0.65rem] text-white">
                    +{photos.length - 6}
                  </span>
                ) : null}
              </div>
            ) : null}
          </>
        ) : null}
      </div>

      <div className="flex flex-1 flex-col px-4 pt-3 pb-3.5">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[0.68rem] text-fg-faint">
          {group.photographer || when ? (
            <span className="inline-flex items-center gap-1 text-fg-muted" title="The camera, and when the photo was taken">
              <svg viewBox="0 0 16 16" aria-hidden="true" className="size-3">
                <path d="M2.5 5.5h2l1.2-1.8h4.6l1.2 1.8h2v7h-11z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
                <circle cx="8" cy="8.8" r="2.1" fill="none" stroke="currentColor" strokeWidth="1.3" />
              </svg>
              {[group.photographer?.split(" · ")[0], when].filter(Boolean).join(" at ")}
            </span>
          ) : null}
          {group.flags.map((flag) => (
            <span
              key={flag}
              title={FLAGS[flag].title}
              className={`rounded-full px-1.5 py-px normal-case tracking-[0.02em] ${
                flag === "label_conflict" ? "bg-lanternfly/15 text-lanternfly" : "bg-inspect/20 text-fg-muted"
              }`}
            >
              {FLAGS[flag].label}
            </span>
          ))}
        </p>

        {split !== null ? (
          <div className="mt-3 text-[0.82rem] leading-relaxed text-fg-muted">
            <p>
              Photos right of the red line become a new plant.{" "}
              <span className="hidden md:inline">
                <Key>←</Key> <Key>→</Key> move it, <Key>↵</Key> split, <Key>esc</Key> cancel.
              </span>
            </p>
            <div className="mt-3 flex gap-2">
              <button type="button" onClick={press({ type: "splitConfirm" })} className="h-8 rounded-full bg-fg px-3.5 text-[0.78rem] text-bg">
                Split here
              </button>
              <button type="button" onClick={press({ type: "splitCancel" })} className="h-8 rounded-full border border-hairline px-3.5 text-[0.78rem]">
                Cancel
              </button>
            </div>
          </div>
        ) : review ? (
          <div className="mt-2.5">
            {reviewedLabel ? (
              <p className="flex items-center gap-2.5">
                <SpeciesDot species={review.label!} />
                <span className="font-display text-[1.28rem] leading-tight tracking-[-0.015em]">{reviewedLabel.label}</span>
              </p>
            ) : (
              <p className="font-display text-[1.28rem] leading-tight tracking-[-0.015em] text-fg-muted italic">Not sure</p>
            )}
            <p className="mt-1 text-[0.75rem] leading-relaxed text-fg-faint">
              {review.status === "confirmed"
                ? "You confirmed the suggestion."
                : review.status === "corrected"
                  ? `Your correction. The model suggested ${lead ? lead.label : "something else"}.`
                  : review.status === "labeled"
                    ? "Your label (no suggestion was available)."
                    : "Left unlabeled: kept out of the field test’s grading."}
            </p>
          </div>
        ) : suggestion && lead ? (
          <div className="mt-2">
            <p className="font-mono text-[0.6rem] tracking-[0.14em] text-fg-faint uppercase">Model suggests</p>
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                act({ type: "accept" });
              }}
              className="mt-1 flex w-full items-center gap-2.5 text-left"
            >
              <SpeciesDot species={top[0].species} />
              <span className="font-display min-w-0 flex-1 truncate text-[1.28rem] leading-tight tracking-[-0.015em]">
                {lead.label}
              </span>
              <span className="font-mono tabular text-[0.78rem] text-fg-muted">{percent(top[0].p)}</span>
            </button>
            <div className="mt-2 h-1 overflow-hidden rounded-full bg-fg/[0.07]">
              <motion.div
                className="h-full rounded-full"
                style={{ background: lead.color }}
                initial={{ width: 0 }}
                animate={{ width: `${Math.max(2, top[0].p * 100)}%` }}
                transition={{ type: "spring", duration: 0.6, bounce: 0 }}
              />
            </div>
            <p className="mt-1.5 text-[0.72rem] leading-snug text-fg-faint">{decisionNote(suggestion)}</p>
            {top.length > 1 ? (
              <ul className="mt-2.5 space-y-0.5">
                {top.slice(1).map((alt, i) => (
                  <li key={alt.species}>
                    <button
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation();
                        act({ type: "pick", species: alt.species });
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-1.5 py-1 text-left text-[0.8rem] text-fg-muted transition-colors hover:bg-fg/[0.05] hover:text-fg"
                    >
                      <Key>{i + 2}</Key>
                      <SpeciesDot species={alt.species} className="size-2" />
                      <span className="min-w-0 flex-1 truncate">{speciesInfo(alt.species).label}</span>
                      <span className="font-mono tabular text-[0.7rem] text-fg-faint">{percent(alt.p)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <div className="mt-3">
            <div className="h-5 w-2/3 animate-pulse rounded-md bg-fg/[0.07]" />
            <p className="mt-2 text-[0.75rem] text-fg-faint">Waiting for the model…</p>
          </div>
        )}

        {split === null && (hint || linked) ? (
          <div className="mt-2.5 border-t border-hairline pt-2">
            {linked ? (
              <p className="flex items-center justify-between gap-2 text-[0.72rem] text-fg-muted">
                <span>
                  Same plant as <span className="font-mono">#{group.number}</span>
                  {group.visits.length ? ` (${group.visits.map((v) => v.session).filter(Boolean).join(", ")})` : ""}
                </span>
                <button
                  type="button"
                  onClick={press({ type: "link", plantId: null })}
                  className="text-fg-faint underline decoration-hairline-strong underline-offset-2 hover:text-fg"
                >
                  Unlink
                </button>
              </p>
            ) : hint ? (
              <>
                <button
                  type="button"
                  aria-expanded={hintOpen}
                  onClick={(event) => {
                    event.stopPropagation();
                    setHintOpen((open) => !open);
                  }}
                  className="flex w-full items-center gap-1.5 text-left text-[0.72rem] text-fg-faint hover:text-fg-muted"
                >
                  <span aria-hidden="true" className={`transition-transform ${hintOpen ? "rotate-90" : ""}`}>
                    ›
                  </span>
                  Possibly #{hint.number} from {hint.session ? `the ${hint.session}` : "earlier"}, {Math.round(hint.distance_m)} m away
                </button>
                <AnimatePresence initial={false}>
                  {hintOpen ? (
                    <motion.div
                      initial={{ height: 0, opacity: 0 }}
                      animate={{ height: "auto", opacity: 1 }}
                      exit={{ height: 0, opacity: 0 }}
                      className="overflow-hidden"
                    >
                      <div className="mt-2 flex items-center gap-3">
                        {hint.thumb ? (
                          <div className="relative h-12 w-16 shrink-0 overflow-hidden rounded-md">
                            <Image src={apiImage(hint.thumb)} alt="" fill sizes="64px" unoptimized className="object-cover" />
                          </div>
                        ) : null}
                        <div className="min-w-0 flex-1 text-[0.72rem] text-fg-muted">
                          {hint.import_name} · {timeOf(hint.start_local)}
                        </div>
                        <button
                          type="button"
                          onClick={press({ type: "link", plantId: hint.plant_id })}
                          className="h-7 shrink-0 rounded-full border border-hairline-strong px-2.5 text-[0.72rem] hover:bg-fg/[0.05]"
                        >
                          Same plant
                        </button>
                      </div>
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </>
            ) : null}
          </div>
        ) : null}

        {split === null ? (
          <div
            className={`mt-auto flex flex-wrap items-center gap-1.5 pt-3 transition-opacity duration-200 ${
              focused ? "opacity-100" : "opacity-100 md:opacity-0 md:group-hover/card:opacity-100"
            }`}
          >
            {review ? null : (
              <>
                {suggestion ? (
                  <button type="button" onClick={press({ type: "accept" })} className="action action-primary">
                    Accept <Key>↵</Key>
                  </button>
                ) : null}
                <button type="button" onClick={press({ type: "search" })} className="action">
                  Species <Key>/</Key>
                </button>
                <button type="button" onClick={press({ type: "unsure" })} className="action">
                  Unsure <Key>U</Key>
                </button>
              </>
            )}
            {photos.length > 1 ? (
              <button type="button" onClick={press({ type: "split" })} className="action">
                Split <Key>S</Key>
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
    </article>
  );
}

export const GroupCard = memo(Card, unchanged);
