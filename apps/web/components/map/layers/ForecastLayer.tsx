"use client";

import type { CanvasSource } from "maplibre-gl";
import { useEffect, useRef } from "react";
import { releaseCanvas } from "@/lib/canvas";
import { paintForecast, type ProbabilityFrames } from "@/lib/forecast/raster";
import { redrapeTerrain, SLOTS } from "@/lib/map/basemap";
import { removeOverlay, visibility } from "@/lib/map/overlay";
import { useTheme } from "@/lib/theme/use-theme";
import { useMap } from "../MapCanvas";

interface Surface {
  context: CanvasRenderingContext2D;
  image: ImageData;
  raster: ProbabilityFrames;
}

const idFor = (propertyId: string) => `forecast-${propertyId}`;

const STEP_YEARS = 0.1;

export function ForecastLayer({
  rasters,
  yearsAhead,
  visible = true,
}: {
  rasters: ReadonlyMap<string, ProbabilityFrames>;
  yearsAhead: number;
  visible?: boolean;
}) {
  const map = useMap();
  const theme = useTheme();
  const surfaces = useRef(new Map<string, Surface>());

  useEffect(() => {
    for (const [propertyId, raster] of rasters) {
      const id = idFor(propertyId);
      const surface = surfaces.current.get(propertyId);
      if (surface && surface.image.width === raster.width && surface.image.height === raster.height) {
        if (surface.raster.corners !== raster.corners) map.getSource<CanvasSource>(id)?.setCoordinates(raster.corners);
        surface.raster = raster;
        continue;
      }
      if (surface) {
        removeOverlay(map, [id], [id]);
        releaseCanvas(surface.context.canvas);
      }
      const canvas = document.createElement("canvas");
      canvas.width = raster.width;
      canvas.height = raster.height;
      const context = canvas.getContext("2d")!;
      surfaces.current.set(propertyId, { context, image: context.createImageData(raster.width, raster.height), raster });
      map.addSource(id, { type: "canvas", canvas, coordinates: raster.corners, animate: false });
      map.addLayer(
        { id, type: "raster", source: id, paint: { "raster-fade-duration": 0, "raster-resampling": "linear" } },
        SLOTS.forecast,
      );
    }
  }, [map, rasters]);

  useEffect(() => {
    const owned = surfaces.current;
    return () => {
      const ids = [...owned.keys()].map(idFor);
      removeOverlay(map, ids, ids);
      for (const surface of owned.values()) releaseCanvas(surface.context.canvas);
      owned.clear();
    };
  }, [map]);

  const step = Math.round(yearsAhead / STEP_YEARS) * STEP_YEARS;
  useEffect(() => {
    for (const [propertyId, surface] of surfaces.current) {
      const raster = rasters.get(propertyId);
      if (!raster) continue;
      paintForecast(raster, step, surface.image);
      surface.context.putImageData(surface.image, 0, 0);
      const source = map.getSource<CanvasSource>(idFor(propertyId));
      source?.play();
      map.once("render", () => source?.pause());
    }
    redrapeTerrain(map);
  }, [map, rasters, step]);

  useEffect(() => {
    for (const propertyId of surfaces.current.keys()) {
      const id = idFor(propertyId);
      map.setLayoutProperty(id, "visibility", visibility(visible && step > 0.02));
      map.setPaintProperty(id, "raster-opacity", theme === "dark" ? 0.92 : 0.82);
    }
  }, [map, rasters, visible, step, theme]);

  return null;
}
