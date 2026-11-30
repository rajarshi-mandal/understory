"use client";

import type { GeoJSONSource, Map as MapLibreMap } from "maplibre-gl";
import { Marker } from "maplibre-gl";
import { useEffect, useEffectEvent, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { MapCanvas, useMap } from "@/components/map/MapCanvas";
import { BasemapPaths } from "@/components/map/layers/BasemapPaths";
import { OffRouteTrails } from "@/components/map/layers/OffRouteTrails";
import { PropertiesLayer } from "@/components/map/layers/PropertiesLayer";
import { RoutesLayer } from "@/components/map/layers/RoutesLayer";
import { TrailsLayer } from "@/components/map/layers/TrailsLayer";
import type { LexingtonData } from "@/lib/data/lexington";
import type { BBox, LngLat } from "@/lib/geo/polygon";
import { SLOTS } from "@/lib/map/basemap";
import { centerOffset, type Inset } from "@/lib/map/camera";
import { EMPTY_COLLECTION, removeOverlay } from "@/lib/map/overlay";
import { resolveColor, type CrewInfo } from "@/lib/live/format";
import { useNow } from "@/lib/live/use-now";
import type { Demo, LocationPing, Message, PatchPoint, TaskStatus, WorkdayDetail } from "@/lib/live/types";
import { speciesInfo } from "@/lib/species";
import { useTheme } from "@/lib/theme/use-theme";

export type MapFocus = { kind: "point"; point: LngLat; nonce: number } | { kind: "workday"; nonce: number } | null;

const STALE_MS = 90_000;
const TRAIL_POINTS = 45;
const DONE_GREEN = "#3fa37a";

export default function LiveMap({
  data,
  workday,
  crew,
  tasks,
  locations,
  messages,
  selectedMessageId,
  onSelectMessage,
  focus,
  getInset,
}: {
  data: LexingtonData | null;
  workday: WorkdayDetail | null;
  crew: CrewInfo[];
  tasks: ReadonlyMap<string, Demo<TaskStatus>>;
  locations: ReadonlyMap<string, Demo<LocationPing>>;
  messages: ReadonlyMap<string, Demo<Message>>;
  selectedMessageId: string | null;
  onSelectMessage: (id: string) => void;
  focus: MapFocus;
  getInset: () => Inset;
}) {
  const pinned = useMemo(() => [...messages.values()].filter((m) => m.lat !== null && m.lon !== null), [messages]);
  return (
    <MapCanvas className="absolute inset-0" viewOffset={() => centerOffset(getInset())}>
      {data ? (
        <>
          <PropertiesLayer data={data.properties} selectedIds={workday?.property_ids ?? []} />
          <TrailsLayer data={data.trails} visible={!workday?.plan} />
          {workday?.plan ? (
            <OffRouteTrails trails={data.trails} routes={workday.plan.routes} propertyIds={workday.property_ids} />
          ) : null}
        </>
      ) : null}
      <BasemapPaths visible={!workday?.plan} />
      {workday?.plan ? <RoutesLayer routes={workday.plan.routes} /> : null}
      <WalkedTrails locations={locations} crew={crew} live={workday?.status === "live"} />
      {workday ? <PatchMarkers patches={workday.patches} tasks={tasks} crew={crew} /> : null}
      <VolunteerDots locations={locations} crew={crew} />
      <MessagePins messages={pinned} crew={crew} selectedId={selectedMessageId} onSelect={onSelectMessage} />
      <LiveCamera workday={workday} focus={focus} getInset={getInset} />
    </MapCanvas>
  );
}

const WALKED = "live-walked";

function WalkedTrails({ locations, crew, live }: { locations: ReadonlyMap<string, LocationPing>; crew: CrewInfo[]; live: boolean }) {
  const map = useMap();
  const theme = useTheme();
  const history = useRef(new Map<string, LngLat[]>());

  useEffect(() => {
    map.addSource(WALKED, { type: "geojson", data: EMPTY_COLLECTION });
    map.addLayer(
      {
        id: WALKED,
        type: "line",
        source: WALKED,
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ["get", "color"], "line-width": 2.6, "line-opacity": 0.55, "line-blur": 0.4 },
      },
      SLOTS.trails,
    );
    return () => removeOverlay(map, [WALKED], [WALKED]);
  }, [map]);

  useEffect(() => {
    if (!live) history.current.clear();
    for (const [id, ping] of locations) {
      const trail = history.current.get(id) ?? [];
      const last = trail.at(-1);
      if (!last || last[0] !== ping.lon || last[1] !== ping.lat) trail.push([ping.lon, ping.lat]);
      history.current.set(id, trail.slice(-TRAIL_POINTS));
    }
    for (const id of history.current.keys()) if (!locations.has(id)) history.current.delete(id);
    const color = new Map(crew.map((c) => [c.id, resolveColor(c.color)]));
    const features = [...history.current]
      .filter(([, trail]) => trail.length > 1)
      .map(([id, trail]) => ({
        type: "Feature" as const,
        geometry: { type: "LineString" as const, coordinates: trail },
        properties: { color: color.get(id) ?? "#8ec5ff" },
      }));
    (map.getSource(WALKED) as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features });
  }, [map, locations, live, crew, theme]);

  return null;
}

type MarkerEntry = { element: HTMLElement; marker: Marker };

class MarkerStore {
  private entries: ReadonlyMap<string, MarkerEntry> = new Map();
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  snapshot = () => this.entries;

  sync(map: MapLibreMap, wanted: ReadonlyMap<string, LngLat>, zIndex?: number) {
    const next = new Map<string, MarkerEntry>();
    for (const [key, point] of wanted) {
      const kept = this.entries.get(key);
      if (kept) {
        next.set(key, kept);
        continue;
      }
      const element = document.createElement("div");
      if (zIndex) element.style.zIndex = String(zIndex);
      next.set(key, { element, marker: new Marker({ element }).setLngLat(point).addTo(map) });
    }
    for (const [key, { marker }] of this.entries) if (!next.has(key)) marker.remove();
    this.entries = next;
    for (const listener of this.listeners) listener();
  }

  clear() {
    for (const { marker } of this.entries.values()) marker.remove();
    this.entries = new Map();
    for (const listener of this.listeners) listener();
  }
}

const NO_MARKERS: ReadonlyMap<string, MarkerEntry> = new Map();

function useMarkers<T>(items: T[], keyOf: (item: T) => string, pointOf: (item: T) => LngLat, options?: { zIndex?: number }) {
  const map = useMap();
  const [store] = useState(() => new MarkerStore());
  const elements = useSyncExternalStore(store.subscribe, store.snapshot, () => NO_MARKERS);
  const wanted = useMemo(() => new Map(items.map((item) => [keyOf(item), pointOf(item)] as const)), [items, keyOf, pointOf]);
  const zIndex = options?.zIndex;

  useEffect(() => store.sync(map, wanted, zIndex), [store, map, wanted, zIndex]);
  useEffect(() => () => store.clear(), [store, map]);

  return elements;
}

const patchKey = (p: PatchPoint) => p.id;
const patchPoint = (p: PatchPoint): LngLat => [p.lon, p.lat];
const pingKey = (p: LocationPing) => p.volunteer_id;
const pingPoint = (p: LocationPing): LngLat => [p.lon, p.lat];
const messageKey = (m: Message) => m.id;
const messagePoint = (m: Message): LngLat => [m.lon ?? 0, m.lat ?? 0];
const DOTS = { zIndex: 3 };
const PINS = { zIndex: 2 };

function PatchMarkers({ patches, tasks, crew }: { patches: PatchPoint[]; tasks: ReadonlyMap<string, TaskStatus>; crew: CrewInfo[] }) {
  const markers = useMarkers(patches, patchKey, patchPoint);
  const colors = new Map(crew.map((c) => [c.id, c.color]));
  return (
    <>
      {patches.map((patch) => {
        const target = markers.get(patch.id);
        if (!target) return null;
        const task = tasks.get(patch.id);
        return createPortal(
          <PatchGlyph patch={patch} status={task?.status ?? "pending"} assignee={task ? colors.get(task.volunteer_id) : undefined} />,
          target.element,
          patch.id,
        );
      })}
    </>
  );
}

function PatchGlyph({ patch, status, assignee }: { patch: PatchPoint; status: TaskStatus["status"]; assignee?: string }) {
  const info = speciesInfo(patch.species);
  const done = status === "done";
  return (
    <div className="relative grid size-7 place-items-center" title={`${info.label} · ${status.replace("_", " ")}`}>
      {status === "pending" ? (
        <span className="animate-breathe absolute inset-0 rounded-full" style={{ background: `color-mix(in oklab, ${info.color} 38%, transparent)` }} />
      ) : null}
      {status === "in_progress" ? (
        <>
          <span className="absolute inset-0.5 rounded-full border-2" style={{ borderColor: assignee ?? info.color }} />
          <span className="absolute inset-0 animate-[live-ring_2.4s_ease-out_infinite] rounded-full border" style={{ borderColor: assignee ?? info.color }} />
        </>
      ) : null}
      {done ? <span key="ripple" className="absolute inset-0 animate-[live-done_1.6s_ease-out_1_both] rounded-full border-2" style={{ borderColor: DONE_GREEN }} /> : null}
      <span
        className={`relative grid size-[15px] place-items-center rounded-full border-2 border-[var(--color-forest-night)] shadow-[0_2px_8px_rgb(0_0_0/0.45)] transition-[background-color,scale] duration-700 ease-[var(--ease-out-quint)] ${
          done ? "scale-125" : ""
        } ${status === "skipped" ? "opacity-50 grayscale" : ""}`}
        style={{ background: done ? DONE_GREEN : info.accent ? `linear-gradient(135deg, ${info.color} 55%, ${info.accent} 55%)` : info.color }}
      >
        <svg viewBox="0 0 12 12" className={`size-2 text-[var(--color-forest-night)] transition-opacity delay-200 duration-500 ${done ? "opacity-100" : "opacity-0"}`} aria-hidden="true">
          <path d="M2.5 6.4 5 8.7l4.6-5.2" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
    </div>
  );
}

interface Glide {
  from: LngLat;
  to: LngLat;
  start: number;
  duration: number;
  current: LngLat;
}

const smooth = (t: number) => t * t * (3 - 2 * t);

function VolunteerDots({ locations, crew }: { locations: ReadonlyMap<string, LocationPing>; crew: CrewInfo[] }) {
  const pings = useMemo(() => [...locations.values()], [locations]);
  const markers = useMarkers(pings, pingKey, pingPoint, DOTS);
  const glides = useRef(new Map<string, Glide>());
  const frame = useRef(0);
  const now = useNow(5000);

  useEffect(() => {
    const t = performance.now();
    for (const ping of pings) {
      const to: LngLat = [ping.lon, ping.lat];
      const glide = glides.current.get(ping.volunteer_id);
      if (!glide) {
        glides.current.set(ping.volunteer_id, { from: to, to, start: t, duration: 0, current: to });
      } else if (glide.to[0] !== to[0] || glide.to[1] !== to[1]) {
        const gap = Math.min(2600, Math.max(500, t - glide.start));
        glides.current.set(ping.volunteer_id, { from: glide.current, to, start: t, duration: gap, current: glide.current });
      }
    }
    const step = (time: number) => {
      let moving = false;
      for (const [id, glide] of glides.current) {
        const k = glide.duration ? Math.min(1, (time - glide.start) / glide.duration) : 1;
        const e = smooth(k);
        glide.current = [glide.from[0] + (glide.to[0] - glide.from[0]) * e, glide.from[1] + (glide.to[1] - glide.from[1]) * e];
        markers.get(id)?.marker.setLngLat(glide.current);
        if (k < 1) moving = true;
      }
      frame.current = moving ? requestAnimationFrame(step) : 0;
    };
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame.current);
  }, [pings, markers]);

  const byId = new Map(crew.map((c, i) => [c.id, { ...c, place: LABEL_PLACES[i % LABEL_PLACES.length] }]));
  return (
    <>
      {pings.map((ping) => {
        const target = markers.get(ping.volunteer_id);
        const member = byId.get(ping.volunteer_id);
        if (!target || !member) return null;
        const stale = now - Date.parse(ping.at) > STALE_MS;
        return createPortal(
          <Dot name={member.name} color={member.color} stale={stale} place={member.place} />,
          target.element,
          ping.volunteer_id,
        );
      })}
    </>
  );
}

const LABEL_PLACES = [
  "top-1/2 left-5 -translate-y-1/2",
  "top-1/2 right-5 -translate-y-1/2",
  "bottom-5 left-1/2 -translate-x-1/2",
  "top-5 left-1/2 -translate-x-1/2",
  "right-4 bottom-4",
  "top-4 left-4",
  "bottom-4 left-4",
  "top-4 right-4",
];

function Dot({ name, color, stale, place }: { name: string; color: string; stale: boolean; place: string }) {
  return (
    <div className={`relative size-4 transition-opacity duration-700 ${stale ? "opacity-45" : ""}`}>
      <span className="animate-breathe absolute -inset-2.5 rounded-full" style={{ background: `color-mix(in oklab, ${color} 34%, transparent)` }} />
      <span className="absolute inset-0 rounded-full border-2 border-white shadow-[0_2px_10px_rgb(0_0_0/0.5)]" style={{ background: color }} />
      <span className={`glass absolute rounded-full px-2 py-0.5 text-[0.7rem] font-medium whitespace-nowrap text-fg ${place}`}>{name}</span>
    </div>
  );
}

function MessagePins({
  messages,
  crew,
  selectedId,
  onSelect,
}: {
  messages: Message[];
  crew: CrewInfo[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const markers = useMarkers(messages, messageKey, messagePoint, PINS);
  const byId = new Map(crew.map((c) => [c.id, c]));
  return (
    <>
      {messages.map((message) => {
        const target = markers.get(message.id);
        if (!target) return null;
        const member = byId.get(message.from_id);
        const selected = message.id === selectedId;
        return createPortal(
          <button
            type="button"
            onClick={() => onSelect(message.id)}
            aria-label={`Message from ${member?.name ?? message.from_id}`}
            className="group relative -translate-y-3 cursor-pointer"
          >
            <span
              className={`grid size-7 place-items-center rounded-full rounded-br-none border-2 border-white text-[11px] text-white shadow-[0_6px_16px_rgb(0_0_0/0.45)] transition-[scale] duration-300 ${
                selected ? "scale-125" : "group-hover:scale-110"
              } ${message.kind === "help" ? "bg-lanternfly" : ""}`}
              style={{ rotate: "45deg", background: message.kind === "help" ? undefined : member?.color ?? "#8ec5ff" }}
            >
              <span style={{ rotate: "-45deg" }}>{message.kind === "help" ? "!" : message.photo_id ? "◉" : "✎"}</span>
            </span>
            {selected ? (
              <span className="glass absolute bottom-9 left-1/2 w-52 -translate-x-1/2 rounded-xl px-2.5 py-1.5 text-left text-[0.72rem] leading-snug text-fg">
                <span className="font-medium">{member?.name ?? message.from_id}:</span> {message.body}
              </span>
            ) : null}
          </button>,
          target.element,
          message.id,
        );
      })}
    </>
  );
}

function boundsOf(points: LngLat[]): BBox | null {
  if (!points.length) return null;
  return [
    Math.min(...points.map((p) => p[0])),
    Math.min(...points.map((p) => p[1])),
    Math.max(...points.map((p) => p[0])),
    Math.max(...points.map((p) => p[1])),
  ];
}

function LiveCamera({ workday, focus, getInset }: { workday: WorkdayDetail | null; focus: MapFocus; getInset: () => Inset }) {
  const map = useMap();
  const insetNow = useEffectEvent(() => getInset());
  const framed = useRef<string | null>(null);

  const frameWorkday = useEffectEvent(() => {
    if (!workday) return;
    const points: LngLat[] = [
      ...workday.patches.map((p): LngLat => [p.lon, p.lat]),
      ...(workday.plan?.routes.filter((r) => r.stops.length).flatMap((r) => r.path.coordinates as LngLat[]) ?? []),
    ];
    const bounds = boundsOf(points);
    if (!bounds) return;
    const inset = insetNow();
    const margin = Math.min(56, window.innerWidth * 0.05);
    const camera = map.cameraForBounds(bounds, {
      padding: { top: inset.top + margin, right: inset.right + margin, bottom: inset.bottom + margin, left: inset.left + margin },
      bearing: 0,
      maxZoom: 17.4,
    });
    if (camera) map.flyTo({ ...camera, pitch: 0, bearing: 0, duration: 2400, essential: true });
  });

  useEffect(() => {
    if (!workday || framed.current === workday.id) return;
    framed.current = workday.id;
    frameWorkday();
  }, [workday]);

  useEffect(() => {
    if (!focus) return;
    if (focus.kind === "workday") frameWorkday();
    else map.flyTo({ center: focus.point, zoom: Math.max(map.getZoom(), 17.2), pitch: 0, bearing: 0, duration: 1400, essential: true, offset: centerOffset(insetNow()) });
  }, [map, focus]);

  return null;
}
