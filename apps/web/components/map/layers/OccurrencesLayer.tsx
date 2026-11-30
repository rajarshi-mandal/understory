"use client";

import type { CircleLayerSpecification, ExpressionSpecification, GeoJSONSource } from "maplibre-gl";
import type { FeatureCollection, Point } from "geojson";
import { useEffect, useMemo } from "react";
import type { Collection, OccurrenceFeature } from "@/lib/contracts";
import { SLOTS } from "@/lib/map/basemap";
import { focusOpacity, focusTest, type Focus } from "@/lib/map/focus";
import { clearFeatureState, EMPTY_COLLECTION, removeOverlay, setPaint, visibility } from "@/lib/map/overlay";
import { PALETTES, type MapPalette } from "@/lib/map/palette";
import { speciesInfo } from "@/lib/species";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

export const REPORT_LAYER = "reports-point";
const RING = "reports-ring";
const SOURCE = "reports";

const selected: ExpressionSpecification = ["boolean", ["feature-state", "selected"], false];

const paint = (test: ExpressionSpecification | null): CircleLayerSpecification["paint"] => ({
  "circle-radius": ["interpolate", ["exponential", 1.6], ["zoom"], 11, 4.5, 15, 12, 18, 34],
  "circle-color": ["get", "color"],
  "circle-blur": 1,
  "circle-opacity": ["*", ["case", selected, 0.95, 0.7], focusOpacity(test)],
  "circle-pitch-alignment": "map",
});

const ringPaint = (p: MapPalette): CircleLayerSpecification["paint"] => ({
  "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 5, 18, 14],
  "circle-color": "rgba(0,0,0,0)",
  "circle-stroke-color": p.areaSelected,
  "circle-stroke-width": 1.5,
  "circle-stroke-opacity": ["case", selected, 1, 0],
  "circle-pitch-alignment": "map",
});

export function OccurrencesLayer({
  data,
  selectedId = null,
  focus = null,
  visible = true,
}: {
  data: Collection<OccurrenceFeature>;
  selectedId?: string | null;
  focus?: Focus;
  visible?: boolean;
}) {
  const map = useMap();
  const theme = useTheme();

  const points = useMemo<FeatureCollection<Point>>(
    () => ({
      type: "FeatureCollection",
      features: data.features
        .filter((f) => f.properties.species)
        .map((f) => ({
          type: "Feature",
          geometry: f.geometry,
          properties: {
            id: f.properties.id,
            property_id: f.properties.property_id ?? null,
            color: speciesInfo(f.properties.species!).color,
          },
        })),
    }),
    [data],
  );

  useEffect(() => {
    map.addSource(SOURCE, { type: "geojson", data: EMPTY_COLLECTION, promoteId: "id" });
    map.addLayer({ id: REPORT_LAYER, type: "circle", source: SOURCE }, SLOTS.patches);
    map.addLayer({ id: RING, type: "circle", source: SOURCE }, SLOTS.patches);
    return () => removeOverlay(map, [REPORT_LAYER, RING], [SOURCE]);
  }, [map]);

  useEffect(() => {
    (map.getSource(SOURCE) as GeoJSONSource).setData(points);
  }, [map, points]);

  const focusKey = JSON.stringify(focus);
  useEffect(() => {
    setPaint(map, REPORT_LAYER, paint(focusTest(JSON.parse(focusKey) as Focus)));
    setPaint(map, RING, ringPaint(PALETTES[theme]));
  }, [map, theme, focusKey]);

  useEffect(() => {
    for (const id of [REPORT_LAYER, RING]) map.setLayoutProperty(id, "visibility", visibility(visible));
  }, [map, visible]);

  useEffect(() => {
    if (!selectedId) return;
    map.setFeatureState({ source: SOURCE, id: selectedId }, { selected: true });
    return () => clearFeatureState(map, SOURCE, selectedId, "selected");
  }, [map, selectedId]);

  return null;
}
