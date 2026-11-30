"use client";

import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { PANEL_WIDTH_PX, SHEET_PEEK_PX, WorkspacePanel } from "@/components/ui/WorkspacePanel";
import {
  currentSummaries,
  fetchLexingtonData,
  STEWARD_PROPERTY_IDS,
  visitables,
  type LexingtonData,
  type PropertySummary,
} from "@/lib/data/lexington";
import type { ProbabilityFrames } from "@/lib/forecast/raster";
import { skipImpact, type SkipImpact } from "@/lib/forecast/skip";
import { forecastPropertyIds, loadForecast, type LoadedForecast } from "@/lib/forecast/source";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import type { Inset } from "@/lib/map/camera";
import { LayerToggles } from "./LayerToggles";
import type { LayerVisibility, MapItem } from "./MissionMap";
import { PatchCard } from "./PatchCard";
import { PropertyDetail } from "./PropertyDetail";
import { PropertyList } from "./PropertyList";
import { ReportCard } from "./ReportCard";
import type { SkipState } from "./SkipWhatIf";
import { YearSlider } from "./YearSlider";

const MissionMap = dynamic(() => import("./MissionMap"), {
  ssr: false,
  loading: () => (
    <div className="absolute inset-0 grid place-items-center">
      <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading terrain</p>
    </div>
  ),
});

interface Selection {
  propertyId: string | null;
  item: { kind: MapItem["kind"]; id: string } | null;
}

const NO_SELECTION: Selection = { propertyId: null, item: null };
const spring = { type: "spring", duration: 0.4, bounce: 0.12 } as const;

const OVERVIEW_LAYERS: LayerVisibility = { patches: false, forecast: false, trails: true, occurrences: true };
const SURVEYED_LAYERS: LayerVisibility = { patches: true, forecast: true, trails: false, occurrences: false };
const PLAYING_LAYERS: LayerVisibility = { patches: false, forecast: true, trails: false, occurrences: false };
const SURVEYED_PROPERTIES = new Set(STEWARD_PROPERTY_IDS);

export function MissionControl({ summaries }: { summaries: PropertySummary[] }) {
  const desktop = useMediaQuery("(min-width: 768px)", true);
  const [data, setData] = useState<LexingtonData | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [forecasts, setForecasts] = useState<ReadonlyMap<string, LoadedForecast>>(new Map());
  const [selection, setSelection] = useState<Selection>(NO_SELECTION);
  const [overview, setOverview] = useState(0);
  const [hoveredPropertyId, setHoveredPropertyId] = useState<string | null>(null);
  const [yearsAhead, setYearsAhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [layers, setLayers] = useState<LayerVisibility>(OVERVIEW_LAYERS);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [skipPatchId, setSkipPatchId] = useState<string | null>(null);
  const [skipResult, setSkipResult] = useState<{ patchId: string; impact: SkipImpact | null } | null>(null);

  const items = useMemo(() => (data ? visitables(data) : new Map()), [data]);

  useEffect(() => {
    const controller = new AbortController();
    fetchLexingtonData(controller.signal)
      .then((loaded) => {
        setData(loaded);
        const params = new URLSearchParams(window.location.search);
        const linked = visitables(loaded).get(params.get("patch") ?? params.get("report") ?? "");
        const propertyId = params.get("property");
        if (linked) setSelection({ propertyId: linked.property_id, item: { kind: linked.kind, id: linked.id } });
        else if (summaries.some((s) => s.id === propertyId)) setSelection({ propertyId, item: null });
        const linkedProperty = linked?.property_id ?? propertyId;
        if (linkedProperty && SURVEYED_PROPERTIES.has(linkedProperty)) setLayers(SURVEYED_LAYERS);
        if (linked) setLayers((current) => ({ ...current, [linked.kind === "report" ? "occurrences" : "patches"]: true }));
        if (linked || propertyId) setSheetOpen(true);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        console.error("Lexington data failed to load", error);
        setLoadError(true);
      });
    return () => controller.abort();
  }, [summaries]);

  useEffect(() => {
    const controller = new AbortController();
    forecastPropertyIds()
      .then((ids) => Promise.allSettled(ids.map(async (id) => [id, await loadForecast(id, controller.signal)] as const)))
      .then((results) => {
        if (controller.signal.aborted) return;
        for (const r of results) if (r.status === "rejected") console.error("Forecast failed to load", r.reason);
        setForecasts(new Map(results.flatMap((r) => (r.status === "fulfilled" ? [r.value] : []))));
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const patch = skipPatchId ? data?.patches.features.find((f) => f.properties.id === skipPatchId) : undefined;
    const base = patch ? forecasts.get(patch.properties.property_id) : undefined;
    if (!patch || !base || !data) return;
    let current = true;
    const neighbours = data.patches.features.filter((f) => f.properties.property_id === patch.properties.property_id);
    skipImpact(patch, neighbours, base)
      .then((impact) => {
        if (!current) return;
        setSkipResult({ patchId: patch.properties.id, impact });
        setYearsAhead(0);
        setPlaying(true);
      })
      .catch((error: unknown) => {
        console.error("Skip forecast failed", error);
        if (current) setSkipResult({ patchId: patch.properties.id, impact: null });
      });
    return () => {
      current = false;
    };
  }, [skipPatchId, data, forecasts]);

  useEffect(() => {
    if (!data) return;
    const params = new URLSearchParams();
    if (selection.propertyId) params.set("property", selection.propertyId);
    if (selection.item) params.set(selection.item.kind, selection.item.id);
    const query = params.toString();
    window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
  }, [data, selection]);

  const selectProperty = useCallback((propertyId: string) => {
    setSelection({ propertyId, item: null });
    setSkipPatchId(null);
    setSheetOpen(true);
    if (SURVEYED_PROPERTIES.has(propertyId)) setLayers(SURVEYED_LAYERS);
  }, []);

  const selectItem = useCallback(
    (id: string) => {
      const item = items.get(id);
      if (!item) return;
      setSelection({ propertyId: item.property_id, item: { kind: item.kind, id } });
      setSkipPatchId((skipping) => (skipping === id ? skipping : null));
      setSheetOpen(true);
      setLayers((current) => ({ ...current, [item.kind === "report" ? "occurrences" : "patches"]: true }));
    },
    [items],
  );

  const back = useCallback(() => {
    const toProperty = Boolean(selection.item && selection.propertyId);
    setSelection((s) => (s.item && s.propertyId ? { ...s, item: null } : NO_SELECTION));
    if (!toProperty) setLayers(OVERVIEW_LAYERS);
    setSkipPatchId(null);
  }, [selection]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [back]);

  const current = useMemo(() => currentSummaries(summaries, data), [summaries, data]);
  const summary = current.find((s) => s.id === selection.propertyId) ?? null;
  const propertyPatches = useMemo(
    () => (data && selection.propertyId ? data.patches.features.filter((f) => f.properties.property_id === selection.propertyId) : null),
    [data, selection.propertyId],
  );
  const propertyReports = useMemo(
    () =>
      data && selection.propertyId
        ? data.occurrences.features.filter((f) => f.properties.property_id === selection.propertyId && f.properties.species)
        : null,
    [data, selection.propertyId],
  );
  const patch = selection.item?.kind === "patch" ? data?.patches.features.find((f) => f.properties.id === selection.item!.id) : undefined;
  const report = selection.item?.kind === "report" ? data?.occurrences.features.find((f) => f.properties.id === selection.item!.id) : undefined;
  const mapItem = useMemo<MapItem | null>(() => {
    const item = selection.item ? items.get(selection.item.id) : undefined;
    return item ? { kind: item.kind, id: item.id, point: item.point } : null;
  }, [items, selection.item]);
  const forecast = selection.propertyId ? forecasts.get(selection.propertyId) : undefined;
  const forecastIds = useMemo(
    () => new Set([...forecasts].filter(([, f]) => f.meta.patches.length > 0).map(([id]) => id)),
    [forecasts],
  );
  const skip: SkipState | null = skipPatchId
    ? skipResult?.patchId === skipPatchId
      ? skipResult.impact
        ? { status: "ready", impact: skipResult.impact }
        : { status: "failed" }
      : { status: "running" }
    : null;
  const skipFrames = skip?.status === "ready" ? skip.impact : null;
  const rasters = useMemo(() => {
    const shown = new Map<string, ProbabilityFrames>([...forecasts].map(([id, f]) => [id, f.raster]));
    if (skipFrames) shown.set(skipFrames.propertyId, skipFrames.frames);
    return shown;
  }, [forecasts, skipFrames]);

  const getInset = useCallback(
    (): Inset =>
      desktop
        ? { top: 72, right: 0, bottom: 112, left: PANEL_WIDTH_PX + 32 }
        : { top: 150, right: 0, bottom: sheetOpen ? Math.round(window.innerHeight * 0.62) : SHEET_PEEK_PX, left: 0 },
    [desktop, sheetOpen],
  );

  const view = patch ? "patch" : report ? "report" : summary ? "property" : "list";
  const backLabel = summary && (patch || report) ? summary.name : "All areas";

  return (
    <main className="absolute inset-0">
      <h1 className="sr-only">Map of Lexington’s conservation land</h1>
      <MissionMap
        data={data}
        summaries={current}
        rasters={rasters}
        yearsAhead={yearsAhead}
        layers={layers}
        selectedPropertyId={selection.propertyId}
        selectedItem={mapItem}
        hoveredPropertyId={hoveredPropertyId}
        overview={overview}
        overviewIds={SURVEYED_PROPERTIES}
        getInset={getInset}
        onSelectProperty={selectProperty}
        onSelectItem={selectItem}
        onHoverProperty={setHoveredPropertyId}
      />

      <WorkspacePanel
        scrollHint
        label="Conservation areas"
        desktop={desktop}
        open={sheetOpen}
        onToggle={() => setSheetOpen((open) => !open)}
        header={
          <>
            {view === "list" ? (
              <h2 className="font-display text-[1.9rem] leading-none tracking-[-0.03em]">Lexington’s woods</h2>
            ) : (
              <button
                type="button"
                onClick={back}
                className="-ml-2 flex h-9 items-center gap-2 rounded-full px-2 text-[0.85rem] text-fg-muted transition-colors hover:text-fg"
              >
                <span aria-hidden="true">←</span>
                {backLabel}
              </button>
            )}
          </>
        }
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={`${view}-${selection.propertyId}-${selection.item?.id}`}
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -18 }}
            transition={spring}
            className="px-5 pt-5 pb-8"
          >
            {patch ? (
              <PatchCard
                patch={patch}
                forecast={forecast}
                yearsAhead={yearsAhead}
                skip={skip}
                onToggleSkip={() => {
                  setSkipPatchId((id) => (id === patch.properties.id ? null : patch.properties.id));
                  setLayers((current) => ({ ...current, forecast: true }));
                }}
              />
            ) : report ? (
              <ReportCard report={report} propertyName={summary?.name ?? null} />
            ) : summary ? (
              <PropertyDetail
                summary={summary}
                patches={propertyPatches}
                reports={propertyReports}
                forecast={forecast}
                yearsAhead={yearsAhead}
                onSelectPatch={selectItem}
                onSelectReport={selectItem}
              />
            ) : (
              <>
                <PropertyList
                  summaries={current}
                  forecastIds={forecastIds}
                  hoveredId={hoveredPropertyId}
                  onHover={setHoveredPropertyId}
                  onSelect={selectProperty}
                />
                {desktop ? null : <LayerToggles value={layers} onChange={setLayers} className="mt-6" />}
              </>
            )}
            {loadError ? (
              <p className="mt-6 rounded-xl border border-lanternfly/40 p-3 text-[0.8rem] text-fg-muted">
                Map data couldn’t be loaded. Check your connection and reload.
              </p>
            ) : null}
          </motion.div>
        </AnimatePresence>
      </WorkspacePanel>

      <div
        className="pointer-events-none absolute inset-x-2 top-[68px] z-10 flex justify-center md:top-auto md:right-4 md:bottom-4"
        style={desktop ? { left: PANEL_WIDTH_PX + 32 } : undefined}
      >
        <YearSlider
          value={yearsAhead}
          onChange={setYearsAhead}
          playing={playing}
          onPlayingChange={setPlaying}
          onPlay={() => {
            setLayers(PLAYING_LAYERS);
            if (!selection.propertyId) setOverview((n) => n + 1);
          }}
          caption={skipFrames ? "added if skipped" : undefined}
          disabled={rasters.size === 0}
          className="pointer-events-auto md:max-w-[38rem]"
        />
      </div>

      {desktop ? (
        <LayerToggles value={layers} onChange={setLayers} className="absolute top-[76px] right-4 z-10 w-56" />
      ) : null}
    </main>
  );
}
