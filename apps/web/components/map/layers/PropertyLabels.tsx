"use client";

import { Marker } from "maplibre-gl";
import { useEffect, useEffectEvent } from "react";
import type { PropertySummary } from "@/lib/data/lexington";
import { useMap } from "../MapCanvas";

const LARGE_AREA_M2 = 150_000;
const GAP_PX = 4;

function declutter(container: HTMLElement) {
  const band = container.dataset.labels;
  const labels = [...container.querySelectorAll<HTMLElement>(".map-label")].sort(
    (a, b) =>
      Number(b.dataset.selected === "true") - Number(a.dataset.selected === "true") ||
      Number(b.dataset.area) - Number(a.dataset.area),
  );
  const placed: DOMRect[] = [];
  for (const label of labels) {
    const hiddenByZoom = band === "none" || (band === "large" && label.dataset.size === "small");
    if (hiddenByZoom && label.dataset.selected !== "true") continue;
    const r = label.getBoundingClientRect();
    const overlaps = placed.some(
      (p) => r.left < p.right + GAP_PX && r.right > p.left - GAP_PX && r.top < p.bottom + GAP_PX && r.bottom > p.top - GAP_PX,
    );
    label.dataset.collides = String(overlaps);
    if (!overlaps) placed.push(r);
  }
}

export function PropertyLabels({
  summaries,
  selectedId,
  onSelect,
}: {
  summaries: PropertySummary[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const map = useMap();
  const select = useEffectEvent((id: string) => onSelect(id));

  useEffect(() => {
    const markers = summaries.map((summary) => {
      const anchor = document.createElement("div");
      const label = document.createElement("button");
      label.type = "button";
      label.className = "map-label";
      label.textContent = summary.name;
      label.dataset.id = summary.id;
      label.dataset.area = String(summary.area_m2);
      label.dataset.size = summary.area_m2 >= LARGE_AREA_M2 ? "large" : "small";
      label.addEventListener("click", (event) => {
        event.stopPropagation();
        select(summary.id);
      });
      anchor.append(label);
      return new Marker({ element: anchor, anchor: "center" }).setLngLat(summary.labelPoint).addTo(map);
    });

    const container = map.getContainer();
    const updateBand = () => {
      const zoom = map.getZoom();
      container.dataset.labels = zoom < 12.2 ? "none" : zoom < 14 ? "large" : "all";
    };
    const onMoveEnd = () => declutter(container);
    updateBand();
    declutter(container);
    map.on("zoom", updateBand);
    map.on("moveend", onMoveEnd);

    return () => {
      map.off("zoom", updateBand);
      map.off("moveend", onMoveEnd);
      for (const marker of markers) marker.remove();
    };
  }, [map, summaries]);

  useEffect(() => {
    const container = map.getContainer();
    for (const label of container.querySelectorAll<HTMLElement>(".map-label")) {
      label.dataset.selected = String(label.dataset.id === selectedId);
    }
    declutter(container);
  }, [map, selectedId, summaries]);

  return null;
}
