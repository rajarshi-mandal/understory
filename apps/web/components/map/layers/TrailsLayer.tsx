"use client";

import type { GeoJSONSource, LineLayerSpecification } from "maplibre-gl";
import { useEffect } from "react";
import type { Collection, TrailFeature } from "@/lib/contracts";
import { SLOTS } from "@/lib/map/basemap";
import { EMPTY_COLLECTION, removeOverlay, setPaint, visibility } from "@/lib/map/overlay";
import { PALETTES, type MapPalette } from "@/lib/map/palette";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

const SOURCE = "trails";
const LAYER = "trails-line";

const paint = (p: MapPalette): LineLayerSpecification["paint"] => ({
  "line-color": p.trail,
  "line-opacity": ["interpolate", ["linear"], ["zoom"], 12, 0.25, 15, 0.6],
  "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 12, 0.5, 18, 2.2],
  "line-dasharray": [2, 1.6],
});

export function TrailsLayer({ data, visible = true }: { data: Collection<TrailFeature>; visible?: boolean }) {
  const map = useMap();
  const theme = useTheme();

  useEffect(() => {
    map.addSource(SOURCE, { type: "geojson", data: EMPTY_COLLECTION });
    map.addLayer({ id: LAYER, type: "line", source: SOURCE, layout: { "line-join": "round", "line-cap": "round" } }, SLOTS.trails);
    return () => removeOverlay(map, [LAYER], [SOURCE]);
  }, [map]);

  useEffect(() => {
    (map.getSource(SOURCE) as GeoJSONSource).setData(data);
  }, [map, data]);

  useEffect(() => {
    setPaint(map, LAYER, paint(PALETTES[theme]));
  }, [map, theme]);

  useEffect(() => {
    map.setLayoutProperty(LAYER, "visibility", visibility(visible));
  }, [map, visible]);

  return null;
}
