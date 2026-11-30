"use client";

import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { MapStatus } from "@/components/ui/Pending";
import { PANEL_WIDTH_PX, SHEET_PEEK_PX, WorkspacePanel } from "@/components/ui/WorkspacePanel";
import { apiStatus, type DataSource } from "@/lib/api/status";
import { currentSummaries, fetchLexingtonData, visitables, type LexingtonData, type PropertySummary } from "@/lib/data/lexington";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import { lexingtonToday } from "@/lib/live/format";
import type { Inset } from "@/lib/map/camera";
import { DEFAULT_PRESET } from "@/lib/plan/presets";
import { bakedPlanKeys, requestPlan, type PlanResult } from "@/lib/plan/source";
import { fromPlanRequest, PlanForm, toPlanRequest, type PlanDraft } from "./PlanForm";
import { PlanResults } from "./PlanResults";

const PlanMap = dynamic(() => import("./PlanMap"), {
  ssr: false,
  loading: () => (
    <div className="absolute inset-0 grid place-items-center">
      <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading terrain</p>
    </div>
  ),
});

const DEFAULT_DRAFT = fromPlanRequest(DEFAULT_PRESET.request);

const spring = { type: "spring", duration: 0.4, bounce: 0.12 } as const;

export function PlanWorkspace({ summaries }: { summaries: PropertySummary[] }) {
  const desktop = useMediaQuery("(min-width: 768px)", true);
  const [data, setData] = useState<LexingtonData | null>(null);
  const [draft, setDraft] = useState<PlanDraft>(DEFAULT_DRAFT);
  const [mode, setMode] = useState<DataSource | null>(null);
  const [bakedKeys, setBakedKeys] = useState<ReadonlySet<string>>(new Set());
  const [result, setResult] = useState<(PlanResult & { draft: PlanDraft }) | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(true);
  const [focusGroupId, setFocusGroupId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchLexingtonData(controller.signal)
      .then((loaded) => {
        setData(loaded);
        const property = new URLSearchParams(window.location.search).get("property");
        if (property && summaries.some((s) => s.id === property)) setDraft((d) => ({ ...d, propertyIds: [property] }));
      })
      .catch((e: unknown) => {
        if (!controller.signal.aborted) setError(`Map data couldn’t be loaded (${(e as Error).message}).`);
      });
    return () => controller.abort();
  }, [summaries]);

  useEffect(() => {
    apiStatus().then((status) => {
      const live = status.api && status.planner;
      setMode(live ? "live" : "baked");
      setDraft((d) => ({ ...d, date: live ? lexingtonToday() : DEFAULT_DRAFT.date }));
    });
    bakedPlanKeys().then(setBakedKeys);
  }, []);

  const submit = async () => {
    setPending(true);
    setError(null);
    try {
      setResult({ ...(await requestPlan(toPlanRequest(draft))), draft });
      setFocusGroupId(null);
      if (!desktop) setSheetOpen(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(false);
    }
  };

  const targets = useMemo(() => (data ? visitables(data) : new Map()), [data]);
  const current = useMemo(() => currentSummaries(summaries, data), [summaries, data]);
  const summariesById = useMemo(() => new Map(current.map((s) => [s.id, s])), [current]);

  const getInset = useCallback(
    (): Inset =>
      desktop
        ? { top: 72, right: 0, bottom: 24, left: PANEL_WIDTH_PX + 32 }
        : { top: 72, right: 0, bottom: sheetOpen ? Math.round(window.innerHeight * 0.62) : SHEET_PEEK_PX, left: 0 },
    [desktop, sheetOpen],
  );

  const shownIds = result ? result.draft.propertyIds : draft.propertyIds;

  return (
    <main className="absolute inset-0">
      <h1 className="sr-only">Plan a volunteer workday</h1>
      <PlanMap
        data={data}
        summaries={current}
        propertyIds={shownIds}
        plan={result?.plan ?? null}
        focusGroupId={focusGroupId}
        visitables={targets}
        getInset={getInset}
      />
      <MapStatus label={pending && mode === "live" ? "Planning the workday" : null} left={desktop ? PANEL_WIDTH_PX + 32 : 0} />

      <WorkspacePanel
        scrollHint={result !== null}
        label="Workday planner"
        desktop={desktop}
        open={sheetOpen}
        onToggle={() => setSheetOpen((open) => !open)}
        header={
          <>
            {result ? (
              <button
                type="button"
                onClick={() => setResult(null)}
                className="-ml-2 flex h-9 items-center gap-2 rounded-full px-2 text-[0.85rem] text-fg-muted transition-colors hover:text-fg"
              >
                <span aria-hidden="true">←</span> Edit the plan
              </button>
            ) : (
              <h2 className="font-display text-[1.75rem] leading-[1.02] tracking-[-0.03em] text-balance">
                Where will this crew do the most good?
              </h2>
            )}
          </>
        }
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={result ? "results" : "form"}
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -18 }}
            transition={spring}
            className="px-5 pt-5 pb-8"
          >
            {result ? (
              <PlanResults
                plan={result.plan}
                draft={result.draft}
                visitables={targets}
                summaries={summariesById}
                focusGroupId={focusGroupId}
                onFocusGroup={setFocusGroupId}
              />
            ) : (
              <PlanForm
                summaries={current}
                draft={draft}
                onChange={setDraft}
                onSubmit={submit}
                pending={pending}
                error={error}
                mode={mode}
                bakedKeys={bakedKeys}
              />
            )}
          </motion.div>
        </AnimatePresence>
      </WorkspacePanel>
    </main>
  );
}
