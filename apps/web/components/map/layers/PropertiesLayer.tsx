"use client";

import type { ExpressionSpecification, FillLayerSpecification, GeoJSONSource, LineLayerSpecification } from "maplibre-gl";
import { useEffect } from "react";
import type { Collection, PropertyFeature } from "@/lib/contracts";
import { SLOTS } from "@/lib/map/basemap";
import { clearFeatureState, EMPTY_COLLECTION, removeOverlay, setPaint } from "@/lib/map/overlay";
import { PALETTES, type MapPalette } from "@/lib/map/palette";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

export const PROPERTY_FILL_LAYER = "properties-fill";
const OUTLINE = "properties-outline";
const GLOW = "properties-glow";
const SOURCE = "properties";

const state = (key: "selected" | "hover"): ExpressionSpecification => ["boolean", ["feature-state", key], false];

function paint(p: MapPalette): {
  fill: FillLayerSpecification["paint"];
  outline: LineLayerSpecification["paint"];
  glow: LineLayerSpecification["paint"];
} {
  return {
    fill: {
      "fill-color": p.area,
      "fill-opacity": ["case", state("selected"), 0.2, state("hover"), 0.16, 0.07],
    },
    outline: {
      "line-color": ["case", state("selected"), p.areaSelected, p.areaOutline],
      "line-opacity": ["case", state("selected"), 0.9, state("hover"), 0.85, 0.5],
      "line-width": ["interpolate", ["linear"], ["zoom"], 11, 0.6, 16, ["case", state("selected"), 1.8, 1.2]],
      "line-blur": 0.6,
    },
    glow: {
      "line-color": p.areaOutline,
      "line-blur": 6,
      "line-width": 8,
      "line-opacity": ["case", state("selected"), 0.3, 0],
    },
  };
}

export function PropertiesLayer({
  data,
  selectedIds,
  hoveredId = null,
}: {
  data: Collection<PropertyFeature>;
  selectedIds: readonly string[];
  hoveredId?: string | null;
}) {
  const map = useMap();
  const theme = useTheme();

  useEffect(() => {
    map.addSource(SOURCE, { type: "geojson", data: EMPTY_COLLECTION, promoteId: "id" });
    map.addLayer({ id: PROPERTY_FILL_LAYER, type: "fill", source: SOURCE }, SLOTS.areas);
    map.addLayer({ id: GLOW, type: "line", source: SOURCE }, SLOTS.areas);
    map.addLayer({ id: OUTLINE, type: "line", source: SOURCE, layout: { "line-join": "round" } }, SLOTS.areas);
    return () => removeOverlay(map, [PROPERTY_FILL_LAYER, GLOW, OUTLINE], [SOURCE]);
  }, [map]);

  useEffect(() => {
    (map.getSource(SOURCE) as GeoJSONSource).setData(data);
  }, [map, data]);

  useEffect(() => {
    const p = paint(PALETTES[theme]);
    setPaint(map, PROPERTY_FILL_LAYER, p.fill);
    setPaint(map, OUTLINE, p.outline);
    setPaint(map, GLOW, p.glow);
  }, [map, theme]);

  const selectedKey = selectedIds.join("|");
  useEffect(() => {
    const ids = selectedKey ? selectedKey.split("|") : [];
    for (const id of ids) map.setFeatureState({ source: SOURCE, id }, { selected: true });
    return () => {
      for (const id of ids) clearFeatureState(map, SOURCE, id, "selected");
    };
  }, [map, selectedKey]);

  useEffect(() => {
    if (!hoveredId) return;
    map.setFeatureState({ source: SOURCE, id: hoveredId }, { hover: true });
    return () => clearFeatureState(map, SOURCE, hoveredId, "hover");
  }, [map, hoveredId]);

  return null;
}
