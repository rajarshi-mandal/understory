"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { AttributionControl, Map as MapLibreMap, NavigationControl, setWorkerUrl } from "maplibre-gl";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { applyBasemapTheme, BASEMAP_TERRAIN, basemapStyle, MAP_ATTRIBUTION, MAPLIBRE_WORKER_URL } from "@/lib/map/basemap";
import { cappedPixelRatio, disposeMap } from "@/lib/map/lifecycle";
import { useTheme } from "@/lib/theme/use-theme";

const MapContext = createContext<MapLibreMap | null>(null);

export function useMap(): MapLibreMap {
  const map = useContext(MapContext);
  if (!map) throw new Error("useMap() must be called inside <MapCanvas>");
  return map;
}

export interface CameraView {
  center: [number, number];
  zoom: number;
  pitch: number;
  bearing: number;
}

export const LEXINGTON_VIEW: CameraView = { center: [-71.229, 42.447], zoom: 12.6, pitch: 50, bearing: -12 };

const MAX_TILE_CACHE = 24;
const IDLE_WAIT_MS = 2000;
const MAX_REBUILDS = 3;

function cameraOf(map: MapLibreMap): CameraView {
  const { lng, lat } = map.getCenter();
  return { center: [lng, lat], zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() };
}

export function MapCanvas({
  view = LEXINGTON_VIEW,
  intro = true,
  viewOffset,
  className,
  children,
}: {
  view?: CameraView;
  intro?: boolean;
  viewOffset?: () => [number, number];
  className?: string;
  children?: React.ReactNode;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibreMap | null>(null);
  const [rebuilds, setRebuilds] = useState(0);
  const resumeAt = useRef<CameraView | null>(null);
  const theme = useTheme();
  const initial = useRef({ view, intro, viewOffset });

  if (rebuilds > MAX_REBUILDS) throw new Error("The map keeps losing its WebGL context");

  useEffect(() => {
    const { view, intro, viewOffset } = initial.current;
    const resumed = resumeAt.current;
    const start = resumed ?? view;
    const animate = !resumed && intro && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    const host = document.createElement("div");
    host.style.cssText = "width:100%;height:100%";
    containerRef.current!.append(host);
    setWorkerUrl(MAPLIBRE_WORKER_URL);
    const instance = new MapLibreMap({
      container: host,
      style: basemapStyle(document.documentElement.dataset.theme === "dark" ? "dark" : "light"),
      center: start.center,
      zoom: animate ? start.zoom - 1.4 : start.zoom,
      pitch: animate ? 20 : start.pitch,
      bearing: animate ? start.bearing + 40 : start.bearing,
      maxPitch: 75,
      attributionControl: false,
      pixelRatio: cappedPixelRatio(),
      maxTileCacheSize: MAX_TILE_CACHE,
      canvasContextAttributes: { antialias: true, preserveDrawingBuffer: false },
    });
    instance.addControl(new AttributionControl({ compact: true, customAttribution: MAP_ATTRIBUTION }), "bottom-right");
    instance.addControl(new NavigationControl({ visualizePitch: true }), "bottom-right");

    let disposed = false;
    const timers: number[] = [];
    const afterIdle = (next: () => void) => {
      const run = () => {
        window.clearTimeout(timer);
        instance.off("idle", run);
        if (!disposed) next();
      };
      const timer = window.setTimeout(run, IDLE_WAIT_MS);
      timers.push(timer);
      instance.once("idle", run);
    };

    instance.once("load", () =>
      afterIdle(() => {
        instance.setTerrain(BASEMAP_TERRAIN);
        afterIdle(() => {
          setMap(instance);
          const offset = !resumed && viewOffset ? { offset: viewOffset() } : {};
          instance.flyTo({ ...start, ...offset, duration: animate ? 4200 : 0, curve: 1.1, essential: true });
        });
      }),
    );

    instance.on("webglcontextlost", () => {
      if (disposed) return;
      resumeAt.current = cameraOf(instance);
      setMap(null);
      setRebuilds((count) => count + 1);
    });

    return () => {
      disposed = true;
      for (const timer of timers) window.clearTimeout(timer);
      setMap(null);
      queueMicrotask(() => {
        disposeMap(instance);
        host.remove();
      });
    };
  }, [rebuilds]);

  useEffect(() => {
    if (map) applyBasemapTheme(map, theme);
  }, [map, theme]);

  return (
    <div className={className}>
      <div ref={containerRef} className="size-full" />
      {map ? <MapContext.Provider value={map}>{children}</MapContext.Provider> : null}
    </div>
  );
}
