import type { Map as MapLibreMap } from "maplibre-gl";
import { releaseCanvas } from "@/lib/canvas";

const LARGE_VIEWPORT_PX = 1_000_000;

export function cappedPixelRatio() {
  const large = window.innerWidth * window.innerHeight >= LARGE_VIEWPORT_PX;
  return Math.min(window.devicePixelRatio || 1, large ? 1.5 : 2);
}

const disposers = new WeakMap<MapLibreMap, (() => void)[]>();

export function onMapDispose(map: MapLibreMap, dispose: () => void) {
  disposers.set(map, [...(disposers.get(map) ?? []), dispose]);
}

export function disposeMap(map: MapLibreMap) {
  const canvas = map.getCanvas();
  const gl = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
  for (const dispose of disposers.get(map) ?? []) attempt("Overlay cleanup", dispose);
  disposers.delete(map);
  attempt("Map removal", () => map.remove());
  if (gl && !gl.isContextLost()) gl.getExtension("WEBGL_lose_context")?.loseContext();
  releaseCanvas(canvas);
}

function attempt(step: string, run: () => void) {
  try {
    run();
  } catch (error) {
    console.error(`${step} failed during map teardown`, error);
  }
}
