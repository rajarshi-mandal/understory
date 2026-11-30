"use client";

import { useEffect } from "react";
import { BASEMAP_PATHS } from "@/lib/map/basemap";
import { visibility } from "@/lib/map/overlay";
import { useMap } from "../MapCanvas";

export function BasemapPaths({ visible }: { visible: boolean }) {
  const map = useMap();
  useEffect(() => {
    if (map.getLayer(BASEMAP_PATHS)) map.setLayoutProperty(BASEMAP_PATHS, "visibility", visibility(visible));
  }, [map, visible]);
  return null;
}
