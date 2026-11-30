"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { photosFromDrop, photosFromInput, type PickedPhotos } from "@/lib/import/files";
import type { ImportListItem } from "@/lib/import/types";
import { formatDate, formatDays } from "@/lib/format";

function FolderIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true" className={className}>
      <path
        d="M6 14.5c0-2 1.6-3.5 3.5-3.5h9.2l3.6 4h16.2c1.9 0 3.5 1.6 3.5 3.5v16.2c0 1.9-1.6 3.5-3.5 3.5H9.5C7.6 38.2 6 36.6 6 34.7V14.5Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M24 33V21.5m0 0-4.6 4.6M24 21.5l4.6 4.6" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function StartPanel({
  recent,
  onPick,
  onOpen,
  error,
}: {
  recent: ImportListItem[] | null;
  onPick: (picked: PickedPhotos) => void;
  onOpen: (id: string) => void;
  error: string | null;
}) {
  const [dragging, setDragging] = useState(false);
  const folderInput = useRef<HTMLInputElement>(null);
  const filesInput = useRef<HTMLInputElement>(null);
  const depth = useRef(0);

  useEffect(() => {
    const enter = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes("Files")) return;
      depth.current += 1;
      setDragging(true);
    };
    const leave = () => {
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setDragging(false);
    };
    const over = (event: DragEvent) => event.preventDefault();
    const drop = (event: DragEvent) => {
      event.preventDefault();
      depth.current = 0;
      setDragging(false);
      if (event.dataTransfer) photosFromDrop(event.dataTransfer).then(onPick);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, [onPick]);

  return (
    <>
      <section className="glass rounded-[1.6rem] p-5 sm:p-8">
        <h2 className="font-display text-[2.15rem] leading-[0.98] tracking-[-0.035em] sm:text-[2.7rem]">
          Import a field session
        </h2>
        <p className="mt-3 text-[0.95rem] leading-relaxed text-fg-muted">
          Drop the photos from a walk, straight from the Photos app. Understory groups them into plants by time and place,
          suggests a species and a decision for each one (pull, don’t pull, or inspect), and maps the invasive ones once
          you’ve confirmed every plant.
        </p>

        <div
          className={`relative mt-6 grid place-items-center overflow-hidden rounded-[1.3rem] border-[1.5px] border-dashed px-5 py-9 text-center transition-[border-color,background-color,transform] duration-300 ease-[var(--ease-out-quint)] sm:py-12 ${
            dragging ? "scale-[1.01] border-accent bg-accent/10" : "border-hairline-strong bg-bg/30"
          }`}
        >
          <FolderIcon className={`size-12 transition-colors ${dragging ? "text-accent" : "text-fg-muted"}`} />
          <p className="font-display mt-3 text-[1.35rem] leading-tight tracking-[-0.02em]">
            {dragging ? "Let go to import" : "Drop a folder or photos here"}
          </p>
          <p className="mt-1.5 max-w-[26rem] text-[0.8rem] leading-relaxed text-fg-faint">
            HEIC, JPEG, or PNG images with location on.
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            <button
              type="button"
              onClick={() => folderInput.current?.click()}
              className="h-10 rounded-full bg-fg px-5 text-[0.85rem] font-medium text-bg transition-transform active:scale-[0.97]"
            >
              Choose a folder
            </button>
            <button
              type="button"
              onClick={() => filesInput.current?.click()}
              className="h-10 rounded-full border border-hairline-strong px-5 text-[0.85rem] transition-colors hover:bg-fg/[0.05]"
            >
              Choose photos
            </button>
          </div>
          <input
            ref={folderInput}
            type="file"
            className="hidden"
            multiple
            {...{ webkitdirectory: "", directory: "" }}
            onChange={(event) => onPick(photosFromInput(event.target.files))}
          />
          <input
            ref={filesInput}
            type="file"
            className="hidden"
            multiple
            accept="image/jpeg,image/png,image/heic,image/heif,.heic,.heif"
            onChange={(event) => onPick(photosFromInput(event.target.files))}
          />
        </div>

        <AnimatePresence>
          {error ? (
            <motion.p
              role="alert"
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }}
              className="mt-4 rounded-xl border border-lanternfly/40 px-3 py-2 text-[0.82rem] text-fg-muted"
            >
              {error}
            </motion.p>
          ) : null}
        </AnimatePresence>

        <p className="mt-6 flex gap-3 rounded-2xl bg-fg/[0.04] px-4 py-3 text-[0.8rem] leading-relaxed text-fg-muted">
          <span aria-hidden="true" className="mt-1 size-2 shrink-0 rounded-full bg-safe" />
          <span>
            You confirm every plant, and the model only suggests. The export records whether you agreed, corrected it, or
            weren’t sure.
          </span>
        </p>
      </section>

      {recent?.length ? (
        <section className="glass mt-3 rounded-[1.6rem] px-5 py-4 sm:px-8">
          <p className="eyebrow">Recent imports</p>
          <ul className="mt-2 divide-y divide-hairline">
            {recent.slice(0, 6).map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => onOpen(item.id)}
                  className="group flex w-full items-center justify-between gap-4 py-3 text-left"
                >
                  <span className="min-w-0">
                    <span className="block truncate text-[0.95rem] group-hover:underline group-hover:decoration-hairline-strong group-hover:underline-offset-4">
                      {item.name}
                    </span>
                    <span className="font-mono text-[0.68rem] text-fg-faint">
                      {item.taken_on?.length ? formatDays(item.taken_on) : formatDate(item.created_at)} with {item.photos} photos
                      {item.species ? ` (${item.species} distinct species)` : ""}
                    </span>
                  </span>
                  <span
                    className={`shrink-0 rounded-full px-2.5 py-1 font-mono text-[0.62rem] tracking-[0.08em] uppercase ${
                      item.committed_at ? "bg-safe/15 text-fg" : "bg-inspect/20 text-fg"
                    }`}
                  >
                    {item.committed_at ? "Committed" : "In review"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
