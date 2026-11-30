import type {
  ExpressionSpecification,
  LayerSpecification,
  Map as MapLibreMap,
  StyleSpecification,
  TerrainSpecification,
} from "maplibre-gl";
import type { Theme } from "@/lib/theme/script";
import { mapAlive, setPaint } from "./overlay";
import { PALETTES, type MapPalette } from "./palette";

export const TERRAIN_TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const TERRAIN_MAXZOOM = 14;
export const MAP_ATTRIBUTION = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© Map Tiles from OpenStreetMap</a>';
export const MAPLIBRE_WORKER_URL = "/vendor/maplibre-gl-worker.js";
export const TERRAIN_EXAGGERATION = 1.6;

export const BASEMAP_PATHS = "road-path";

export const SLOTS = {
  forecast: "slot:forecast",
  areas: "slot:areas",
  trails: "slot:trails",
  patches: "slot:patches",
} as const;

const OMT = "openmaptiles";
const zoomWidth = (...stops: number[]): ExpressionSpecification =>
  ["interpolate", ["exponential", 1.6], ["zoom"], ...stops] as ExpressionSpecification;
const classIn = (...classes: string[]): ExpressionSpecification => ["in", ["get", "class"], ["literal", classes]];
const slot = (id: string): LayerSpecification => ({ id, type: "background", layout: { visibility: "none" } });
const name: ExpressionSpecification = ["coalesce", ["get", "name:en"], ["get", "name"]];

function basemapLayers(p: MapPalette): LayerSpecification[] {
  return [
    { id: "background", type: "background", paint: { "background-color": p.background } },
    { id: "landcover-wood", type: "fill", source: OMT, "source-layer": "landcover", filter: classIn("wood"), paint: { "fill-color": p.wood } },
    { id: "landcover-grass", type: "fill", source: OMT, "source-layer": "landcover", filter: classIn("grass", "farmland"), paint: { "fill-color": p.grass } },
    { id: "landcover-wetland", type: "fill", source: OMT, "source-layer": "landcover", filter: classIn("wetland"), paint: { "fill-color": p.wetland } },
    { id: "landuse-residential", type: "fill", source: OMT, "source-layer": "landuse", filter: classIn("residential", "suburb", "neighbourhood"), paint: { "fill-color": p.residential } },
    { id: "park", type: "fill", source: OMT, "source-layer": "park", paint: { "fill-color": p.park, "fill-opacity": 0.7 } },
    {
      id: "hillshade",
      type: "hillshade",
      source: "hillshade-dem",
      paint: {
        "hillshade-shadow-color": p.hillshade.shadow,
        "hillshade-highlight-color": p.hillshade.highlight,
        "hillshade-accent-color": p.hillshade.accent,
        "hillshade-exaggeration": p.hillshade.exaggeration,
      },
    },
    { id: "water", type: "fill", source: OMT, "source-layer": "water", paint: { "fill-color": p.water } },
    { id: "waterway", type: "line", source: OMT, "source-layer": "waterway", paint: { "line-color": p.waterway, "line-width": zoomWidth(10, 0.4, 16, 2.2) } },
    slot(SLOTS.forecast),
    {
      id: BASEMAP_PATHS,
      type: "line",
      source: OMT,
      "source-layer": "transportation",
      minzoom: 13,
      filter: classIn("path", "track"),
      layout: { "line-cap": "round" },
      paint: { "line-color": p.path, "line-width": zoomWidth(13, 0.5, 18, 1.4), "line-dasharray": [1, 2.5] },
    },
    {
      id: "road-minor",
      type: "line",
      source: OMT,
      "source-layer": "transportation",
      filter: classIn("minor", "service"),
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": p.roadMinor, "line-width": zoomWidth(11, 0.3, 18, 7) },
    },
    {
      id: "road-major",
      type: "line",
      source: OMT,
      "source-layer": "transportation",
      filter: classIn("primary", "secondary", "tertiary", "trunk"),
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": p.roadMajor, "line-width": zoomWidth(9, 0.5, 18, 12) },
    },
    {
      id: "road-motorway",
      type: "line",
      source: OMT,
      "source-layer": "transportation",
      filter: classIn("motorway"),
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": p.roadMotorway, "line-width": zoomWidth(8, 0.8, 18, 16) },
    },
    {
      id: "rail",
      type: "line",
      source: OMT,
      "source-layer": "transportation",
      filter: classIn("rail", "transit"),
      paint: { "line-color": p.rail, "line-width": zoomWidth(11, 0.5, 18, 2), "line-dasharray": [3, 3] },
    },
    { id: "building", type: "fill", source: OMT, "source-layer": "building", minzoom: 14, paint: { "fill-color": p.building, "fill-opacity": 0.85 } },
    {
      id: "boundary-town",
      type: "line",
      source: OMT,
      "source-layer": "boundary",
      filter: ["==", ["get", "admin_level"], 8],
      paint: { "line-color": p.boundary, "line-width": 1, "line-dasharray": [4, 3] },
    },
    slot(SLOTS.areas),
    slot(SLOTS.trails),
    {
      id: "label-water",
      type: "symbol",
      source: OMT,
      "source-layer": "water_name",
      layout: { "text-field": name, "text-font": ["Noto Sans Italic"], "text-size": 11, "text-letter-spacing": 0.05 },
      paint: { "text-color": p.waterLabel, "text-halo-color": p.labelHalo, "text-halo-width": 1.2 },
    },
    {
      id: "label-road",
      type: "symbol",
      source: OMT,
      "source-layer": "transportation_name",
      minzoom: 14.5,
      layout: {
        "symbol-placement": "line",
        "text-field": name,
        "text-font": ["Noto Sans Regular"],
        "text-size": 10.5,
        "text-letter-spacing": 0.04,
      },
      paint: { "text-color": p.labelMinor, "text-halo-color": p.labelHalo, "text-halo-width": 1.2 },
    },
    {
      id: "label-place",
      type: "symbol",
      source: OMT,
      "source-layer": "place",
      filter: classIn("city", "town", "village", "suburb", "hamlet"),
      layout: {
        "text-field": name,
        "text-font": ["Noto Sans Regular"],
        "text-size": ["interpolate", ["linear"], ["zoom"], 9, 10, 14, 13],
        "text-transform": "uppercase",
        "text-letter-spacing": 0.22,
        "text-max-width": 8,
      },
      paint: { "text-color": p.label, "text-halo-color": p.labelHalo, "text-halo-width": 1.4 },
    },
    slot(SLOTS.patches),
  ];
}

export const BASEMAP_TERRAIN: TerrainSpecification = { source: "terrain-dem", exaggeration: TERRAIN_EXAGGERATION };

export function basemapStyle(theme: Theme): StyleSpecification {
  const palette = PALETTES[theme];
  const dem = {
    type: "raster-dem" as const,
    tiles: [TERRAIN_TILES],
    tileSize: 256,
    maxzoom: TERRAIN_MAXZOOM,
    encoding: "terrarium" as const,
    attribution: "",
  };
  return {
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: {
      [OMT]: { type: "vector", url: "https://tiles.openfreemap.org/planet", attribution: "" },
      "terrain-dem": dem,
      "hillshade-dem": dem,
    },
    sky: palette.sky,
    layers: basemapLayers(palette),
  };
}

export function redrapeTerrain(map: MapLibreMap) {
  type RttCache = { releaseAllRTT(): void };
  const terrain = (map as MapLibreMap & { terrain?: { tileManager?: RttCache } | null }).terrain;
  terrain?.tileManager?.releaseAllRTT();
  map.triggerRepaint();
}

export function applyBasemapTheme(map: MapLibreMap, theme: Theme) {
  const palette = PALETTES[theme];
  for (const layer of basemapLayers(palette)) {
    if ("paint" in layer) setPaint(map, layer.id, layer.paint);
  }
  map.setSky(palette.sky);
  redrapeTerrain(map);
  map.once("idle", () => {
    if (mapAlive(map)) redrapeTerrain(map);
  });
}
