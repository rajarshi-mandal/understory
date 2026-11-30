"use client";

import type { GeoJSONSource, LineLayerSpecification } from "maplibre-gl";
import { useEffect, useMemo } from "react";
import type { Collection, PlanRoute, TrailFeature } from "@/lib/contracts";
import type { LngLat } from "@/lib/geo/polygon";
import { SLOTS } from "@/lib/map/basemap";
import { EMPTY_COLLECTION, removeOverlay, setPaint } from "@/lib/map/overlay";
import { PALETTES, type MapPalette } from "@/lib/map/palette";
import { offRoute, splitAt } from "@/lib/map/route-stripes";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

const SOURCE = "off-route-trails";
const LAYER = "off-route-trails-line";

const paint = (p: MapPalette): LineLayerSpecification["paint"] => ({
  "line-color": p.offRoute,
  "line-opacity": 0.7,
  "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 13, 0.8, 18, 2.2],
});

export function OffRouteTrails({
  trails,
  routes,
  propertyIds,
}: {
  trails: Collection<TrailFeature>;
  routes: PlanRoute[];
  propertyIds: string[];
}) {
  const map = useMap();
  const theme = useTheme();
  const areasKey = propertyIds.join("|");

  const lines = useMemo(() => {
    const areas = new Set(areasKey.split("|"));
    const ofAreas = trails.features
      .filter((trail) => trail.properties.property_ids?.some((id) => areas.has(id)))
      .flatMap((trail) =>
        trail.geometry.type === "LineString" ? [trail.geometry.coordinates] : trail.geometry.coordinates,
      ) as LngLat[][];
    const drawn = routes.map((route) => route.path.coordinates as LngLat[]);
    return offRoute(ofAreas, splitAt(drawn, drawn.flat()));
  }, [trails, routes, areasKey]);

  useEffect(() => {
    map.addSource(SOURCE, { type: "geojson", data: EMPTY_COLLECTION });
    map.addLayer({ id: LAYER, type: "line", source: SOURCE, layout: { "line-join": "round", "line-cap": "round" } }, SLOTS.trails);
    return () => removeOverlay(map, [LAYER], [SOURCE]);
  }, [map]);

  useEffect(() => {
    (map.getSource(SOURCE) as GeoJSONSource).setData({
      type: "Feature",
      properties: {},
      geometry: { type: "MultiLineString", coordinates: lines },
    });
  }, [map, lines]);

  useEffect(() => {
    setPaint(map, LAYER, paint(PALETTES[theme]));
  }, [map, theme]);

  return null;
}
