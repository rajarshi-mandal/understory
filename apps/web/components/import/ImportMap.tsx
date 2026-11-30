"use client";

import type { CircleLayerSpecification, ExpressionSpecification, GeoJSONSource, LngLatBoundsLike } from "maplibre-gl";
import { LngLatBounds, Marker } from "maplibre-gl";
import type { FeatureCollection, Point } from "geojson";
import { useEffect, useMemo, useRef, useState } from "react";
import { MapCanvas, useMap } from "@/components/map/MapCanvas";
import { PropertiesLayer } from "@/components/map/layers/PropertiesLayer";
import { TrailsLayer } from "@/components/map/layers/TrailsLayer";
import { fetchLexingtonData, type LexingtonData } from "@/lib/data/lexington";
import { commitTour, FLY_MS } from "@/lib/import/motion";
import type { CommittedPatch, PlantGroup } from "@/lib/import/types";
import { SLOTS } from "@/lib/map/basemap";
import { clearFeatureState, EMPTY_COLLECTION, removeOverlay, setPaint } from "@/lib/map/overlay";
import { PALETTES } from "@/lib/map/palette";
import { speciesInfo } from "@/lib/species";
import { useTheme } from "@/lib/theme/use-theme";

const SOURCE = "import-groups";
const CORE = "import-groups-core";
const RING = "import-groups-ring";

interface Props {
  groups: PlantGroup[];
  focusId: string | null;
  patches: CommittedPatch[];
  mode: "start" | "uploading" | "review" | "committed";
  wide: boolean;
  stripPx: number;
}

function GroupsLayer({ groups, focusId }: { groups: PlantGroup[]; focusId: string | null }) {
  const map = useMap();
  const theme = useTheme();
  const points = useMemo<FeatureCollection<Point>>(
    () => ({
      type: "FeatureCollection",
      features: groups.flatMap((g) => {
        const { lat, lon } = g.location;
        if (lat == null || lon == null) return [];
        const species = g.review?.label ?? g.suggestion?.top[0]?.species;
        return [
          {
            type: "Feature",
            id: g.id,
            geometry: { type: "Point", coordinates: [lon, lat] },
            properties: {
              id: g.id,
              color: species ? speciesInfo(species).color : "#9A8F7C",
              reviewed: Boolean(g.review),
              unsure: g.review?.status === "unsure",
            },
          },
        ];
      }),
    }),
    [groups],
  );

  useEffect(() => {
    map.addSource(SOURCE, { type: "geojson", data: EMPTY_COLLECTION, promoteId: "id" });
    map.addLayer({ id: RING, type: "circle", source: SOURCE }, SLOTS.patches);
    map.addLayer({ id: CORE, type: "circle", source: SOURCE }, SLOTS.patches);
    return () => removeOverlay(map, [RING, CORE], [SOURCE]);
  }, [map]);

  useEffect(() => {
    (map.getSource(SOURCE) as GeoJSONSource).setData(points);
  }, [map, points]);

  useEffect(() => {
    const p = PALETTES[theme];
    const focused: ExpressionSpecification = ["boolean", ["feature-state", "focused"], false];
    const core: CircleLayerSpecification["paint"] = {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 13, ["case", focused, 5, 2.6], 18, ["case", focused, 11, 7]],
      "circle-color": ["case", ["get", "unsure"], "#E0B000", ["get", "color"]],
      "circle-opacity": ["case", ["get", "reviewed"], 1, 0.25],
      "circle-stroke-color": ["case", ["get", "reviewed"], p.patchStroke, ["get", "color"]],
      "circle-stroke-width": ["case", focused, 2.4, 1.4],
      "circle-pitch-alignment": "map",
    };
    const ring: CircleLayerSpecification["paint"] = {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 13, 11, 18, 24],
      "circle-color": "rgba(0,0,0,0)",
      "circle-stroke-color": p.areaSelected,
      "circle-stroke-width": 1.5,
      "circle-stroke-opacity": ["case", focused, 1, 0],
      "circle-pitch-alignment": "map",
    };
    setPaint(map, CORE, core);
    setPaint(map, RING, ring);
  }, [map, theme]);

  useEffect(() => {
    if (!focusId || !map.getSource(SOURCE)) return;
    map.setFeatureState({ source: SOURCE, id: focusId }, { focused: true });
    return () => clearFeatureState(map, SOURCE, focusId, "focused");
  }, [map, focusId, points]);

  return null;
}

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function DropPins({ patches }: { patches: CommittedPatch[] }) {
  const map = useMap();
  useEffect(() => {
    const { dropAt } = commitTour(patches, reducedMotion());
    const markers = patches.map((patch) => {
      const info = speciesInfo(patch.species);
      const element = document.createElement("div");
      element.className = "drop-pin";
      element.style.setProperty("--pin", info.color);
      element.style.setProperty("--pin-accent", info.accent ?? info.color);
      element.style.setProperty("--delay", `${dropAt.get(patch.id) ?? 0}ms`);
      element.title = `${info.label} · #${patch.number}`;
      element.innerHTML =
        '<span class="drop-pin-ripple"></span><span class="drop-pin-shadow"></span><span class="drop-pin-body"><span class="drop-pin-head"></span><span class="drop-pin-stem"></span></span>';
      return new Marker({ element, anchor: "bottom" }).setLngLat([patch.lon, patch.lat]).addTo(map);
    });
    return () => {
      for (const marker of markers) marker.remove();
    };
  }, [map, patches]);
  return null;
}

function Camera({ groups, focusId, patches, mode, wide, stripPx }: Props) {
  const map = useMap();
  const framed = useRef<string | null>(null);

  const padding = () => {
    const width = map.getContainer().clientWidth;
    const height = map.getContainer().clientHeight;
    if (mode === "committed") {
      return wide ? { top: 110, right: 80, bottom: 150, left: 470 } : { top: 96, right: 32, bottom: Math.round(height * 0.55), left: 32 };
    }
    if (mode === "review" && wide) return { top: 110, right: 40, bottom: 50, left: Math.max(40, width - stripPx + 40) };
    return { top: 110, right: 40, bottom: 60, left: 40 };
  };

  const frame = (points: [number, number][], options: { pitch: number; duration: number; maxZoom: number }) => {
    const bounds = points.reduce((b, p) => b.extend(p), new LngLatBounds(points[0], points[0]));
    const camera = map.cameraForBounds(bounds as LngLatBoundsLike, { padding: padding(), maxZoom: options.maxZoom });
    if (camera) map.flyTo({ ...camera, pitch: options.pitch, bearing: -14, duration: options.duration, essential: true });
  };

  const located = groups.filter((g) => g.location.lat != null && g.location.lon != null);
  const key = mode === "committed" ? `patches:${patches.map((p) => p.id).join(",")}` : `groups:${located.length > 0}`;
  useEffect(() => {
    if (framed.current === key || mode === "start" || mode === "uploading") return;
    if (mode !== "committed") {
      if (!located.length) return;
      framed.current = key;
      frame(located.map((g) => [g.location.lon!, g.location.lat!]), { pitch: 40, duration: 1400, maxZoom: 17.4 });
      return;
    }
    if (!patches.length) return;
    framed.current = key;
    const tour = commitTour(patches, reducedMotion());
    const timers = tour.stops.map((stop) =>
      window.setTimeout(
        () => frame(stop.patches.map((p) => [p.lon, p.lat]), { pitch: 54, duration: FLY_MS, maxZoom: 18.3 }),
        stop.departMs,
      ),
    );
    if (tour.stops.length > 1) {
      timers.push(
        window.setTimeout(() => frame(patches.map((p) => [p.lon, p.lat]), { pitch: 40, duration: 2200, maxZoom: 17 }), tour.endMs),
      );
    }
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [map, key]);

  const focused = groups.find((g) => g.id === focusId);
  const lon = focused?.location.lon;
  const lat = focused?.location.lat;
  useEffect(() => {
    if (mode !== "review" || !wide || lon == null || lat == null) return;
    const p = padding();
    map.easeTo({
      center: [lon, lat],
      zoom: Math.max(map.getZoom(), 16.6),
      offset: [(p.left - p.right) / 2, (p.top - p.bottom) / 2],
      duration: 650,
      essential: true,
    });
  }, [map, lon, lat, mode, wide]);

  return null;
}

export default function ImportMap(props: Props) {
  const [data, setData] = useState<LexingtonData | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetchLexingtonData(controller.signal)
      .then(setData)
      .catch((error: unknown) => {
        if (!controller.signal.aborted) console.error("Map layers failed to load", error);
      });
    return () => controller.abort();
  }, []);
  const propertyIds = useMemo(() => {
    const ids = new Set<string>();
    for (const g of props.groups) if (g.property) ids.add(g.property.id);
    for (const p of props.patches) if (p.property_id) ids.add(p.property_id);
    return [...ids];
  }, [props.groups, props.patches]);

  return (
    <MapCanvas className="absolute inset-0">
      {data ? (
        <>
          <PropertiesLayer data={data.properties} selectedIds={propertyIds} />
          <TrailsLayer data={data.trails} />
        </>
      ) : null}
      <GroupsLayer groups={props.groups} focusId={props.focusId} />
      <DropPins patches={props.patches} />
      <Camera {...props} />
    </MapCanvas>
  );
}
