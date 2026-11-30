import type { SkySpecification } from "maplibre-gl";
import type { Theme } from "@/lib/theme/script";

export interface MapPalette {
  background: string;
  wood: string;
  grass: string;
  wetland: string;
  residential: string;
  park: string;
  water: string;
  waterway: string;
  hillshade: { shadow: string; highlight: string; accent: string; exaggeration: number };
  roadMinor: string;
  roadMajor: string;
  roadMotorway: string;
  path: string;
  rail: string;
  building: string;
  boundary: string;
  label: string;
  labelMinor: string;
  labelHalo: string;
  waterLabel: string;
  sky: SkySpecification;

  area: string;
  areaOutline: string;
  areaSelected: string;
  trail: string;
  offRoute: string;
  patchStroke: string;
}

export const PALETTES: Record<Theme, MapPalette> = {
  dark: {
    background: "#0b1410",
    wood: "#0f1e17",
    grass: "#101b15",
    wetland: "#0d1b19",
    residential: "#111a15",
    park: "#10201a",
    water: "#0a1f25",
    waterway: "#12343c",
    hillshade: { shadow: "#000000", highlight: "#2b4a3a", accent: "#06100b", exaggeration: 0.45 },
    roadMinor: "#1b2a22",
    roadMajor: "#26392f",
    roadMotorway: "#2f4539",
    path: "#33473b",
    rail: "#24352c",
    building: "#14211a",
    boundary: "#3a4d42",
    label: "#a8afa3",
    labelMinor: "#6c786d",
    labelHalo: "#0b1410",
    waterLabel: "#4f8a99",
    sky: {
      "sky-color": "#08100c",
      "horizon-color": "#1b2d24",
      "fog-color": "#0b1410",
      "fog-ground-blend": 0.55,
      "horizon-fog-blend": 0.7,
      "sky-horizon-blend": 0.75,
      "atmosphere-blend": 0,
    },

    area: "#3f9a6d",
    areaOutline: "#7cc7a0",
    areaSelected: "#eaf6ee",
    trail: "#e6dfcc",
    offRoute: "#f4f1ea",
    patchStroke: "#0b1410",
  },
  light: {
    background: "#efebe1",
    wood: "#e1e2cf",
    grass: "#e8e7d8",
    wetland: "#dde3d6",
    residential: "#ebe6da",
    park: "#dfe4d0",
    water: "#c3d7dd",
    waterway: "#a2c2cc",
    hillshade: { shadow: "#5c513e", highlight: "#ffffff", accent: "#8a7d63", exaggeration: 0.32 },
    roadMinor: "#fbf9f3",
    roadMajor: "#f6f1e4",
    roadMotorway: "#efe5cf",
    path: "#a99f8a",
    rail: "#c9c0ad",
    building: "#ddd5c5",
    boundary: "#a39a86",
    label: "#4b4d46",
    labelMinor: "#7b7b72",
    labelHalo: "#f4f1ea",
    waterLabel: "#4f7f8c",
    sky: {
      "sky-color": "#f4f1ea",
      "horizon-color": "#e3dfd4",
      "fog-color": "#efebe1",
      "fog-ground-blend": 0.55,
      "horizon-fog-blend": 0.7,
      "sky-horizon-blend": 0.75,
      "atmosphere-blend": 0,
    },

    area: "#2f5d45",
    areaOutline: "#2f5d45",
    areaSelected: "#13261c",
    trail: "#5c5240",
    offRoute: "#4a4a46",
    patchStroke: "#f4f1ea",
  },
};
