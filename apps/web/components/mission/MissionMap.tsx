"use client";

import type { MapMouseEvent } from "maplibre-gl";
import { useEffect, useEffectEvent, useRef } from "react";
import { LEXINGTON_VIEW, MapCanvas, useMap } from "@/components/map/MapCanvas";
import { ForecastLayer } from "@/components/map/layers/ForecastLayer";
import { OccurrencesLayer, REPORT_LAYER } from "@/components/map/layers/OccurrencesLayer";
import { PATCH_CORE_LAYER, PatchesLayer } from "@/components/map/layers/PatchesLayer";
import { PROPERTY_FILL_LAYER, PropertiesLayer } from "@/components/map/layers/PropertiesLayer";
import { PropertyLabels } from "@/components/map/layers/PropertyLabels";
import { TrailsLayer } from "@/components/map/layers/TrailsLayer";
import type { LexingtonData, PropertySummary } from "@/lib/data/lexington";
import type { ProbabilityFrames } from "@/lib/forecast/raster";
import type { LngLat } from "@/lib/geo/polygon";
import { centerOffset, type Inset } from "@/lib/map/camera";

export interface MapItem {
  kind: "patch" | "report";
  id: string;
  point: LngLat;
}

export interface LayerVisibility {
  patches: boolean;
  trails: boolean;
  forecast: boolean;
  occurrences: boolean;
}

interface MissionMapProps {
  data: LexingtonData | null;
  summaries: PropertySummary[];
  rasters: ReadonlyMap<string, ProbabilityFrames>;
  yearsAhead: number;
  layers: LayerVisibility;
  selectedPropertyId: string | null;
  selectedItem: MapItem | null;
  hoveredPropertyId: string | null;
  overview: number;
  overviewIds: ReadonlySet<string>;
  getInset: () => Inset;
  onSelectProperty: (id: string) => void;
  onSelectItem: (id: string) => void;
  onHoverProperty: (id: string | null) => void;
}

export default function MissionMap(props: MissionMapProps) {
  const { data, summaries, rasters, yearsAhead, layers, selectedPropertyId, selectedItem, hoveredPropertyId } = props;
  const focus = selectedPropertyId ? { property: selectedPropertyId } : null;
  return (
    <MapCanvas className="absolute inset-0" viewOffset={() => centerOffset(props.getInset())}>
      <ForecastLayer rasters={rasters} yearsAhead={yearsAhead} visible={layers.forecast} />
      {data ? (
        <>
          <PropertiesLayer
            data={data.properties}
            selectedIds={selectedPropertyId ? [selectedPropertyId] : []}
            hoveredId={hoveredPropertyId}
          />
          <TrailsLayer data={data.trails} visible={layers.trails} />
          <OccurrencesLayer
            data={data.occurrences}
            selectedId={selectedItem?.kind === "report" ? selectedItem.id : null}
            focus={focus}
            visible={layers.occurrences}
          />
          <PatchesLayer
            patches={data.patches.features}
            selectedId={selectedItem?.kind === "patch" ? selectedItem.id : null}
            focus={focus}
            visible={layers.patches}
          />
        </>
      ) : null}
      <PropertyLabels summaries={summaries} selectedId={selectedPropertyId} onSelect={props.onSelectProperty} />
      <Interactions
        onSelectProperty={props.onSelectProperty}
        onSelectItem={props.onSelectItem}
        onHoverProperty={props.onHoverProperty}
      />
      <CameraDirector
        summaries={summaries}
        propertyId={selectedPropertyId}
        item={selectedItem}
        overview={props.overview}
        overviewIds={props.overviewIds}
        getInset={props.getInset}
      />
    </MapCanvas>
  );
}

function Interactions({
  onSelectProperty,
  onSelectItem,
  onHoverProperty,
}: Pick<MissionMapProps, "onSelectProperty" | "onSelectItem" | "onHoverProperty">) {
  const map = useMap();
  const selectProperty = useEffectEvent(onSelectProperty);
  const selectItem = useEffectEvent(onSelectItem);
  const hoverProperty = useEffectEvent(onHoverProperty);

  useEffect(() => {
    const SLOP = 7;
    const hits = (event: MapMouseEvent) => {
      const { x, y } = event.point;
      const near = (layer: string) =>
        map.getLayer(layer)
          ? map.queryRenderedFeatures([[x - SLOP, y - SLOP], [x + SLOP, y + SLOP]], { layers: [layer] })[0]
          : undefined;
      const item = near(PATCH_CORE_LAYER) ?? near(REPORT_LAYER);
      const property = map.getLayer(PROPERTY_FILL_LAYER)
        ? map.queryRenderedFeatures(event.point, { layers: [PROPERTY_FILL_LAYER] })[0]
        : undefined;
      return {
        itemId: item?.properties.id as string | undefined,
        propertyId: property?.properties.id as string | undefined,
      };
    };

    let hovered: string | null = null;
    const setHovered = (id: string | null) => {
      if (id === hovered) return;
      hovered = id;
      hoverProperty(id);
    };
    const onMove = (event: MapMouseEvent) => {
      const { itemId, propertyId } = hits(event);
      map.getCanvas().style.cursor = itemId || propertyId ? "pointer" : "";
      setHovered(propertyId ?? null);
    };
    const onLeave = () => setHovered(null);
    const onClick = (event: MapMouseEvent) => {
      const { itemId, propertyId } = hits(event);
      if (itemId) selectItem(itemId);
      else if (propertyId) selectProperty(propertyId);
    };

    map.on("mousemove", onMove);
    map.on("mouseout", onLeave);
    map.on("click", onClick);
    return () => {
      map.off("mousemove", onMove);
      map.off("mouseout", onLeave);
      map.off("click", onClick);
    };
  }, [map]);

  return null;
}

function CameraDirector({
  summaries,
  propertyId,
  item,
  overview,
  overviewIds,
  getInset,
}: {
  summaries: PropertySummary[];
  propertyId: string | null;
  item: MapItem | null;
  overview: number;
  overviewIds: ReadonlySet<string>;
  getInset: () => Inset;
}) {
  const map = useMap();
  const moved = useRef(false);
  const insetNow = useEffectEvent(() => getInset());
  const summariesNow = useEffectEvent(() => summaries);

  useEffect(() => {
    if (!overview) return;
    const boxes = summariesNow()
      .filter((s) => overviewIds.has(s.id))
      .map((s) => s.bbox);
    if (!boxes.length) return;
    const inset = insetNow();
    const margin = 40;
    const camera = map.cameraForBounds(
      [Math.min(...boxes.map((b) => b[0])), Math.min(...boxes.map((b) => b[1])), Math.max(...boxes.map((b) => b[2])), Math.max(...boxes.map((b) => b[3]))],
      {
        padding: { top: inset.top + margin, right: inset.right + margin, bottom: inset.bottom + margin, left: inset.left + margin },
        bearing: 0,
      },
    );
    if (!camera) return;
    moved.current = true;
    map.flyTo({ ...camera, pitch: 0, bearing: 0, duration: 2200, essential: true });
  }, [map, overview, overviewIds]);

  useEffect(() => {
    const inset = insetNow();
    if (item) {
      moved.current = true;
      map.flyTo({
        center: item.point,
        zoom: Math.max(map.getZoom(), 17.6),
        pitch: 0,
        bearing: 0,
        offset: centerOffset(inset),
        duration: 1600,
        essential: true,
      });
      return;
    }
    const summary = summaries.find((s) => s.id === propertyId);
    if (summary) {
      moved.current = true;
      const margin = 56;
      const camera = map.cameraForBounds(summary.bbox, {
        padding: {
          top: inset.top + margin,
          right: inset.right + margin,
          bottom: inset.bottom + margin,
          left: inset.left + margin,
        },
        bearing: 0,
      });
      if (camera) map.flyTo({ ...camera, pitch: 0, bearing: 0, duration: 2200, essential: true });
    } else if (moved.current) {
      map.flyTo({ ...LEXINGTON_VIEW, offset: centerOffset(inset), duration: 2000, essential: true });
    }
  }, [map, summaries, propertyId, item]);

  return null;
}
