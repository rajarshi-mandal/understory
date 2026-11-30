"use client";

import { Marker } from "maplibre-gl";
import { useEffect } from "react";
import type { PlanRoute } from "@/lib/contracts";
import type { Visitable } from "@/lib/data/lexington";
import { distanceM } from "@/lib/geo/polygon";
import { useMap } from "../MapCanvas";
import { ROUTE_DRAW_MS, routeProgressToTime } from "./RoutesLayer";

function stopProgress(route: PlanRoute, points: [number, number][]) {
  const path = route.path.coordinates;
  const along = [0];
  for (let k = 1; k < path.length; k++) along.push(along[k - 1] + distanceM(path[k - 1], path[k]));
  const total = along.at(-1) || 1;
  let cursor = 0;
  return points.map((point) => {
    let best = cursor;
    for (let k = cursor; k < path.length; k++) {
      if (distanceM(path[k], point) < distanceM(path[best], point)) best = k;
    }
    cursor = best;
    return along[best] / total;
  });
}

export function StopMarkers({ routes, visitables }: { routes: PlanRoute[]; visitables: ReadonlyMap<string, Visitable> }) {
  const map = useMap();

  useEffect(() => {
    const markers = routes.flatMap((route, r) => {
      const stops = route.stops.flatMap((stop) => {
        const target = visitables.get(stop.patch_id);
        return target ? [target.point] : [];
      });
      const progress = stopProgress(route, stops);
      return stops.map((point, i) => {
        const element = document.createElement("div");
        element.className = "stop-marker";
        element.textContent = String(i + 1);
        element.style.setProperty("--route", `var(--route-${(r % 6) + 1})`);
        element.style.animationDelay = `${Math.round(routeProgressToTime(progress[i]) * ROUTE_DRAW_MS)}ms`;
        return new Marker({ element }).setLngLat(point).addTo(map);
      });
    });
    return () => {
      for (const marker of markers) marker.remove();
    };
  }, [map, routes, visitables]);

  return null;
}
