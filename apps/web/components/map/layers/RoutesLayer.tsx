"use client";

import { PathStyleExtension, type PathStyleExtensionProps } from "@deck.gl/extensions";
import { TripsLayer } from "@deck.gl/geo-layers";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { Map as MapLibreMap } from "maplibre-gl";
import { useEffect, useMemo, useState } from "react";
import type { PlanRoute } from "@/lib/contracts";
import { distanceM, type LngLat } from "@/lib/geo/polygon";
import { SLOTS } from "@/lib/map/basemap";
import { terrainHeights } from "@/lib/map/elevation";
import { onMapDispose } from "@/lib/map/lifecycle";
import { mapAlive } from "@/lib/map/overlay";
import { firstReached, pointKey, routeStripes, splitAt } from "@/lib/map/route-stripes";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

type RGB = [number, number, number];

type Interleaved = { beforeId?: string };

interface StripeTrip {
  index: number;
  path: [number, number, number][];
  timestamps: number[];
  offset: number;
}

export const ROUTE_DRAW_MS = 5200;
const HOVER_M = 2.5;
const WIDTH_PX = 4;
const LANE = 1.3;

function routeColors(): RGB[] {
  const style = getComputedStyle(document.documentElement);
  return [1, 2, 3, 4, 5, 6].map((i) => {
    const hex = style.getPropertyValue(`--route-${i}`).trim().replace("#", "");
    return [0, 2, 4].map((o) => parseInt(hex.slice(o, o + 2), 16)) as RGB;
  });
}

function exposeTransformForDeck(map: MapLibreMap) {
  if ("transform" in map) return;
  Object.defineProperty(map, "transform", {
    configurable: true,
    get: () => ({ height: map.getCanvas().clientHeight, elevation: map.getCenterElevation() }),
  });
}

const overlays = new WeakMap<MapLibreMap, MapboxOverlay>();
function overlayFor(map: MapLibreMap) {
  let overlay = overlays.get(map);
  if (!overlay) {
    exposeTransformForDeck(map);
    const created = new MapboxOverlay({ interleaved: true, layers: [] });
    map.addControl(created);
    overlays.set(map, created);
    onMapDispose(map, () => created.finalize());
    overlay = created;
  }
  return overlay;
}

const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

export function routeProgressToTime(progress: number) {
  let lo = 0, hi = 1;
  for (let i = 0; i < 24; i++) {
    const mid = (lo + hi) / 2;
    if (easeInOut(mid) < progress) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}

export function RoutesLayer({ routes }: { routes: PlanRoute[] }) {
  const map = useMap();
  const theme = useTheme();
  const paths = useMemo(() => {
    const drawn = routes.map((route) => route.path.coordinates as LngLat[]);
    return splitAt(drawn, drawn.flat());
  }, [routes]);
  const [heights, setHeights] = useState<Map<string, number> | null>(null);

  useEffect(() => {
    let cancelled = false;
    const unique = [...new Map(paths.flat().map((point) => [pointKey(point), point])).values()];
    terrainHeights(unique)
      .then((lifted) => {
        if (!cancelled) setHeights(new Map(unique.map((point, i) => [pointKey(point), lifted[i] + HOVER_M])));
      })
      .catch((error: unknown) => console.error("Terrain heights unavailable for routes", error));
    return () => {
      cancelled = true;
    };
  }, [paths]);

  const trips = useMemo<StripeTrip[]>(() => {
    if (!heights) return [];
    const reached = firstReached(paths, distanceM);
    return routeStripes(paths).map(({ index, path, offset }) => ({
      index,
      offset,
      path: path.map((point) => [point[0], point[1], heights.get(pointKey(point)) ?? 0]),
      timestamps: path.map((point) => reached[index].get(pointKey(point)) ?? 1),
    }));
  }, [paths, heights]);

  useEffect(() => {
    if (!trips.length) return;
    const overlay = overlayFor(map);
    const colors = routeColors();
    const layers = (time: number) => [
      new TripsLayer<StripeTrip, Interleaved & PathStyleExtensionProps<StripeTrip>>({
        id: "route-stripes",
        data: trips,
        getPath: (d) => d.path,
        getTimestamps: (d) => d.timestamps,
        getColor: (d) => colors[d.index % colors.length],
        getWidth: WIDTH_PX,
        widthUnits: "pixels",
        getOffset: (d) => d.offset * LANE,
        extensions: [new PathStyleExtension({ offset: true })],
        capRounded: true,
        jointRounded: true,
        fadeTrail: false,
        trailLength: 2,
        currentTime: time,
        parameters: { depthCompare: "always", depthWriteEnabled: false },
        beforeId: SLOTS.patches,
      }),
    ];

    const clear = () => {
      if (mapAlive(map)) overlay.setProps({ layers: [] });
    };
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      overlay.setProps({ layers: layers(1) });
      return clear;
    }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / ROUTE_DRAW_MS);
      overlay.setProps({ layers: layers(easeInOut(t)) });
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      clear();
    };
  }, [map, trips, theme]);

  return null;
}
