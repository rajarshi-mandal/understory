"use client";

import { useEffect, useEffectEvent } from "react";
import { MapCanvas, useMap } from "@/components/map/MapCanvas";
import { BasemapPaths } from "@/components/map/layers/BasemapPaths";
import { OccurrencesLayer } from "@/components/map/layers/OccurrencesLayer";
import { OffRouteTrails } from "@/components/map/layers/OffRouteTrails";
import { PatchesLayer } from "@/components/map/layers/PatchesLayer";
import { PropertiesLayer } from "@/components/map/layers/PropertiesLayer";
import { RoutesLayer } from "@/components/map/layers/RoutesLayer";
import { StopMarkers } from "@/components/map/layers/StopMarkers";
import { TrailsLayer } from "@/components/map/layers/TrailsLayer";
import type { Position } from "geojson";
import type { PlanResponse } from "@/lib/contracts";
import type { LexingtonData, PropertySummary, Visitable } from "@/lib/data/lexington";
import type { BBox } from "@/lib/geo/polygon";
import { centerOffset, type Inset } from "@/lib/map/camera";
import type { Focus } from "@/lib/map/focus";

export default function PlanMap({
  data,
  summaries,
  propertyIds,
  plan,
  focusGroupId,
  visitables,
  getInset,
}: {
  data: LexingtonData | null;
  summaries: PropertySummary[];
  propertyIds: string[];
  plan: PlanResponse | null;
  focusGroupId: string | null;
  visitables: ReadonlyMap<string, Visitable>;
  getInset: () => Inset;
}) {
  const focus: Focus = plan
    ? { ids: plan.selected_patch_ids }
    : {
        ids: [...visitables.values()]
          .filter((v) => v.kind === "patch" && v.property_id && propertyIds.includes(v.property_id))
          .map((v) => v.id),
      };

  return (
    <MapCanvas className="absolute inset-0" viewOffset={() => centerOffset(getInset())}>
      {data ? (
        <>
          <PropertiesLayer data={data.properties} selectedIds={propertyIds} />
          <TrailsLayer data={data.trails} visible={!plan} />
          {plan ? <OffRouteTrails trails={data.trails} routes={plan.routes} propertyIds={propertyIds} /> : null}
          <OccurrencesLayer data={data.occurrences} focus={focus} />
          <PatchesLayer patches={data.patches.features} focus={focus} />
        </>
      ) : null}
      <BasemapPaths visible={!plan} />
      {plan ? (
        <>
          <RoutesLayer routes={plan.routes} />
          <StopMarkers routes={plan.routes} visitables={visitables} />
        </>
      ) : null}
      <PlanCamera
        summaries={summaries}
        propertyIds={propertyIds}
        plan={plan}
        focusGroupId={focusGroupId}
        getInset={getInset}
      />
    </MapCanvas>
  );
}

function boundsOf(points: Position[]): BBox {
  return [
    Math.min(...points.map((p) => p[0])),
    Math.min(...points.map((p) => p[1])),
    Math.max(...points.map((p) => p[0])),
    Math.max(...points.map((p) => p[1])),
  ];
}

function PlanCamera({
  summaries,
  propertyIds,
  plan,
  focusGroupId,
  getInset,
}: {
  summaries: PropertySummary[];
  propertyIds: string[];
  plan: PlanResponse | null;
  focusGroupId: string | null;
  getInset: () => Inset;
}) {
  const map = useMap();
  const insetNow = useEffectEvent(() => getInset());
  const areasKey = propertyIds.join("|");

  useEffect(() => {
    const routes = plan?.routes.filter((r) => r.stops.length && (!focusGroupId || r.group_id === focusGroupId));
    const routePoints = routes?.flatMap((r) => r.path.coordinates) ?? [];
    const areaBoxes = summaries.filter((s) => areasKey.split("|").includes(s.id)).map((s) => s.bbox);
    const bounds = routePoints.length
      ? boundsOf(routePoints)
      : areaBoxes.length
        ? boundsOf(areaBoxes.flatMap(([w, s, e, n]) => [[w, s], [e, n]]))
        : null;
    if (!bounds) return;
    const inset = insetNow();
    const margin = Math.min(focusGroupId ? 96 : 64, window.innerWidth * 0.06);
    const camera = map.cameraForBounds(bounds, {
      padding: { top: inset.top + margin, right: inset.right + margin, bottom: inset.bottom + margin, left: inset.left + margin },
      bearing: 0,
    });
    if (camera) map.flyTo({ ...camera, pitch: 0, bearing: 0, duration: 2000, essential: true });
  }, [map, summaries, areasKey, plan, focusGroupId]);

  return null;
}
