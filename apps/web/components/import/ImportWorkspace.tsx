"use client";

import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { importApi, ImportError, uploadPhotos, type UploadProgress } from "@/lib/import/client";
import { nameFor, type PickedPhotos } from "@/lib/import/files";
import type { CommitSummary, ImportListItem } from "@/lib/import/types";
import { useImport } from "@/lib/import/use-import";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import { CommitPanel } from "./CommitPanel";
import { ReviewBoard } from "./ReviewBoard";
import { StartPanel } from "./StartPanel";
import { UploadPanel } from "./UploadPanel";

const ImportMap = dynamic(() => import("./ImportMap"), {
  ssr: false,
  loading: () => null,
});

const spring = { type: "spring", duration: 0.5, bounce: 0.12 } as const;
export const MAP_STRIP_PX = 420;

type Phase = "resolving" | "start" | "uploading" | "review" | "committed";

function setUrl(id: string | null) {
  const url = new URL(window.location.href);
  if (id) url.searchParams.set("id", id);
  else url.searchParams.delete("id");
  window.history.replaceState(null, "", url);
}

export function ImportWorkspace() {
  const wide = useMediaQuery("(min-width: 1100px)", true);
  const [importId, setImportId] = useState<string | null>(null);
  const [phase, setPhase] = useState<Phase>("resolving");
  const [recent, setRecent] = useState<ImportListItem[] | null>(null);
  const [upload, setUpload] = useState<UploadProgress | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [committed, setCommitted] = useState<CommitSummary | null>(null);
  const [focusId, setFocusId] = useState<string | null>(null);
  const session = useImport(importId);

  useEffect(() => {
    const controller = new AbortController();
    const id = new URLSearchParams(window.location.search).get("id");
    (id ? importApi.status(id, controller.signal) : Promise.reject(new Error("no import in the URL")))
      .then(() => {
        setImportId(id);
        setPhase("review");
      })
      .catch((e: unknown) => {
        if ((e as Error).name === "AbortError") return;
        if (id) setUrl(null);
        setPhase("start");
      });
    importApi
      .list(controller.signal)
      .then(setRecent)
      .catch((e: unknown) => {
        if ((e as Error).name !== "AbortError") setRecent([]);
      });
    return () => controller.abort();
  }, []);

  const start = useCallback(async (picked: PickedPhotos) => {
    if (!picked.files.length) {
      setFailure("No JPEG, PNG, or HEIC photos found there.");
      return;
    }
    setFailure(null);
    setPhase("uploading");
    setUpload({ files: picked.files.length, sent: 0, bytes: picked.files.reduce((s, f) => s + f.file.size, 0), sentBytes: 0, skipped: [] });
    const controller = new AbortController();
    try {
      const created = await importApi.create(nameFor(picked));
      setImportId(created.id);
      setUrl(created.id);
      await uploadPhotos(created.id, picked.files, setUpload, controller.signal);
      await importApi.analyze(created.id);
      setPhase("review");
    } catch (e) {
      setFailure(e instanceof ImportError ? e.message : "The upload failed.");
      setPhase("start");
    }
  }, []);

  const open = useCallback((id: string) => {
    setImportId(id);
    setUrl(id);
    setCommitted(null);
    setPhase("review");
  }, []);

  const reset = useCallback(() => {
    setImportId(null);
    setUrl(null);
    setPhase("start");
    setUpload(null);
    setCommitted(null);
    setFocusId(null);
    importApi.list().then(setRecent).catch(() => setRecent([]));
  }, []);

  const onCommitted = useCallback((summary: CommitSummary) => {
    setCommitted(summary);
    setPhase("committed");
  }, []);

  const state = session.state;
  const groups = useMemo(() => state?.groups ?? [], [state?.groups]);
  const reviewInset = wide ? { top: 76, right: 0, bottom: 16, left: 0 } : null;

  return (
    <main className="absolute inset-0">
      <h1 className="sr-only">Import photos</h1>
      <ImportMap
        groups={phase === "review" ? groups : []}
        focusId={phase === "review" ? focusId : null}
        patches={phase === "committed" ? committed?.patches ?? [] : []}
        mode={phase === "resolving" ? "start" : phase}
        wide={wide}
        stripPx={MAP_STRIP_PX}
      />

      <AnimatePresence mode="wait">
        {phase === "resolving" ? (
          <motion.p
            key="resolving"
            exit={{ opacity: 0 }}
            className="eyebrow absolute inset-0 grid animate-pulse place-items-center normal-case tracking-[0.04em]"
          >
            Opening
          </motion.p>
        ) : null}
        {phase === "start" || phase === "uploading" ? (
          <motion.div
            key="start"
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -16, transition: { duration: 0.2 } }}
            transition={spring}
            className="no-scrollbar absolute inset-0 z-20 overflow-y-auto px-3 pt-[84px] pb-6 sm:px-6"
          >
            <div className="mx-auto w-full max-w-[44rem]">
              {phase === "uploading" && upload ? (
                <UploadPanel progress={upload} server={session.state?.progress ?? null} />
              ) : (
                <StartPanel recent={recent} onPick={start} onOpen={open} error={failure} />
              )}
            </div>
          </motion.div>
        ) : null}

        {phase === "review" && importId ? (
          <motion.section
            key="review"
            aria-label="Review plants"
            initial={{ opacity: 0, y: 28 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, x: -40, transition: { duration: 0.35 } }}
            transition={spring}
            className="glass absolute inset-x-2 top-[72px] bottom-2 z-20 flex flex-col overflow-hidden rounded-[1.6rem] sm:inset-x-4 sm:top-[76px] sm:bottom-4"
            style={reviewInset ? { right: MAP_STRIP_PX } : undefined}
          >
            <ReviewBoard
              importId={importId}
              session={session}
              focusId={focusId}
              onFocus={setFocusId}
              onCommitted={onCommitted}
              onNew={reset}
            />
          </motion.section>
        ) : null}

        {phase === "committed" && committed && state ? (
          <motion.div
            key="committed"
            initial={{ opacity: 0, x: -24 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ ...spring, delay: 0.25 }}
            className="pointer-events-none absolute inset-x-2 bottom-2 z-20 md:top-[76px] md:right-auto md:bottom-4 md:left-4 md:w-[400px]"
          >
            <CommitPanel
              summary={committed}
              state={state}
              onBack={() => setPhase("review")}
              onNew={reset}
            />
          </motion.div>
        ) : null}
      </AnimatePresence>

      {session.error && phase !== "start" ? (
        <p
          role="alert"
          className="glass absolute top-[84px] left-1/2 z-30 -translate-x-1/2 rounded-full px-4 py-2 text-[0.8rem] text-fg-muted"
        >
          <span className="mr-2 inline-block size-2 rounded-full bg-lanternfly align-middle" aria-hidden="true" />
          {session.error.message}
        </p>
      ) : null}
    </main>
  );
}
