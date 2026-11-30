"use client";

import type { CircleLayerSpecification, ExpressionSpecification, GeoJSONSource, SymbolLayerSpecification } from "maplibre-gl";
import type { FeatureCollection, Point } from "geojson";
import { useEffect, useMemo } from "react";
import type { PatchFeature, PatchStatus } from "@/lib/contracts";
import { patchPoint } from "@/lib/data/lexington";
import { SLOTS } from "@/lib/map/basemap";
import { focusOpacity, focusTest, type Focus } from "@/lib/map/focus";
import { addMarkerImages, markerImage } from "@/lib/map/marker-shapes";
import { clearFeatureState, EMPTY_COLLECTION, removeOverlay, setPaint, visibility } from "@/lib/map/overlay";
import { PALETTES, type MapPalette } from "@/lib/map/palette";
import { speciesInfo, speciesShape } from "@/lib/species";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

export const PATCH_CORE_LAYER = "patch-core";
const RING = "patch-ring";
const SOURCE = "patches";

interface PatchPointProps {
  id: string;
  property_id: string;
  shape: string;
  color: string;
  accent: string | null;
  status: PatchStatus;
}

const selected: ExpressionSpecification = ["boolean", ["feature-state", "selected"], false];
const cleared: ExpressionSpecification = ["==", ["get", "status"], "cleared"];

function paint(p: MapPalette, test: ExpressionSpecification | null) {
  const focus = focusOpacity(test);
  const core: SymbolLayerSpecification["paint"] = {
    "icon-color": ["case", cleared, "rgba(0,0,0,0)", ["get", "color"]],
    "icon-halo-color": ["case", cleared, ["get", "color"], ["coalesce", ["get", "accent"], p.patchStroke]],
    "icon-halo-width": ["case", selected, 2.2, cleared, 1.6, 1.1],
    "icon-opacity": ["*", ["case", ["==", ["get", "status"], "treated"], 0.55, 1], focus],
  };
  const ring: CircleLayerSpecification["paint"] = {
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 7, 18, 18],
    "circle-color": "rgba(0,0,0,0)",
    "circle-stroke-color": p.areaSelected,
    "circle-stroke-width": 1.5,
    "circle-stroke-opacity": ["case", selected, 1, 0],
    "circle-pitch-alignment": "map",
  };
  return { core, ring };
}

export function PatchesLayer({
  patches,
  selectedId = null,
  focus = null,
  visible = true,
}: {
  patches: PatchFeature[];
  selectedId?: string | null;
  focus?: Focus;
  visible?: boolean;
}) {
  const map = useMap();
  const theme = useTheme();

  const points = useMemo<FeatureCollection<Point, PatchPointProps>>(
    () => ({
      type: "FeatureCollection",
      features: patches.map((patch) => {
        const { id, property_id, species, status } = patch.properties;
        const info = speciesInfo(species);
        return {
          type: "Feature",
          geometry: { type: "Point", coordinates: patchPoint(patch) },
          properties: {
            id,
            property_id,
            shape: markerImage(speciesShape(species)),
            color: info.color,
            accent: info.accent ?? null,
            status,
          },
        };
      }),
    }),
    [patches],
  );

  useEffect(() => {
    addMarkerImages(map);
    map.addSource(SOURCE, { type: "geojson", data: EMPTY_COLLECTION, promoteId: "id" });
    map.addLayer({ id: RING, type: "circle", source: SOURCE }, SLOTS.patches);
    map.addLayer(
      {
        id: PATCH_CORE_LAYER,
        type: "symbol",
        source: SOURCE,
        layout: {
          "icon-image": ["get", "shape"],
          "icon-size": ["interpolate", ["linear"], ["zoom"], 11, 0.2, 15, 0.38, 18, 0.62],
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
          "icon-pitch-alignment": "map",
          "icon-rotation-alignment": "map",
        },
      },
      SLOTS.patches,
    );
    return () => removeOverlay(map, [RING, PATCH_CORE_LAYER], [SOURCE]);
  }, [map]);

  useEffect(() => {
    (map.getSource(SOURCE) as GeoJSONSource).setData(points);
  }, [map, points]);

  const focusKey = JSON.stringify(focus);
  useEffect(() => {
    const p = paint(PALETTES[theme], focusTest(JSON.parse(focusKey) as Focus));
    setPaint(map, PATCH_CORE_LAYER, p.core);
    setPaint(map, RING, p.ring);
  }, [map, theme, focusKey]);

  useEffect(() => {
    for (const id of [RING, PATCH_CORE_LAYER]) map.setLayoutProperty(id, "visibility", visibility(visible));
  }, [map, visible]);

  useEffect(() => {
    if (!selectedId) return;
    map.setFeatureState({ source: SOURCE, id: selectedId }, { selected: true });
    return () => clearFeatureState(map, SOURCE, selectedId, "selected");
  }, [map, selectedId]);

  return null;
}
