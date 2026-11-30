import type { FeatureCollection } from "geojson";
import type { AllPaintProperties, Map as MapLibreMap } from "maplibre-gl";

export const EMPTY_COLLECTION: FeatureCollection = { type: "FeatureCollection", features: [] };

export function setPaint(map: MapLibreMap, layerId: string, paint: object | undefined) {
  for (const [property, value] of Object.entries(paint ?? {})) {
    map.setPaintProperty(layerId, property as keyof AllPaintProperties, value);
  }
}

export const mapAlive = (map: MapLibreMap) => Boolean(map.style);

export function clearFeatureState(map: MapLibreMap, source: string, id: string, key: string) {
  if (mapAlive(map) && map.getSource(source)) map.setFeatureState({ source, id }, { [key]: false });
}

export function removeOverlay(map: MapLibreMap, layers: string[], sources: string[]) {
  if (!mapAlive(map)) return;
  for (const id of layers) if (map.getLayer(id)) map.removeLayer(id);
  for (const id of sources) if (map.getSource(id)) map.removeSource(id);
}

export const visibility = (visible: boolean) => (visible ? "visible" : "none");
