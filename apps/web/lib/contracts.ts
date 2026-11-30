import type {
  Feature,
  FeatureCollection,
  LineString,
  MultiLineString,
  MultiPolygon,
  Point,
  Polygon,
} from "geojson";
import type { LngLat } from "./geo/polygon";
import type { SpeciesKey } from "./species";

export type Collection<F extends Feature> = FeatureCollection<F["geometry"], F["properties"]> & {
  features: F[];
};

export interface PropertyProps {
  id: string;
  name: string;
  town: string;
  area_m2: number;
}

export type PropertyFeature = Feature<Polygon | MultiPolygon, PropertyProps>;

export type PatchStatus = "active" | "treated" | "cleared" | "monitoring";
export type DecisionAction = "pull" | "dont_pull" | "inspect";
export type PatchSource = "field" | "inat" | "manual";

export interface PatchPhoto {
  id: string;
  url: string;
  taken_at: string;
  heading_deg?: number;
}

export interface Decision {
  label: SpeciesKey;
  pred_set: SpeciesKey[];
  action: DecisionAction;
  alpha: number | null;
}

export interface Phenology {
  fruiting?: boolean | null;
  colored_leaves?: boolean | null;
}

export interface PatchProps {
  id: string;
  property_id: string;
  species: SpeciesKey;
  status: PatchStatus;
  area_m2: number | null;
  height_m?: number | null;
  phenology: Phenology;
  observed_at: string;
  photos: PatchPhoto[];
  decision: Decision;
  source: PatchSource;
  notes?: string;
}

export type PatchFeature = Feature<Point | Polygon, PatchProps>;

export interface TrailProps {
  id?: string;
  name?: string | null;
  property_ids?: string[];
}

export type TrailFeature = Feature<LineString | MultiLineString, TrailProps>;

export interface OccurrenceProps {
  id: string;
  species: SpeciesKey | null;
  taxon_name?: string;
  observed_on?: string | null;
  url?: string;
  property_id?: string | null;
  in_lexington?: boolean;
}

export type OccurrenceFeature = Feature<Point, OccurrenceProps>;

export interface LocalForecastRequest {
  property_id: string;
  horizon_years: number[];
  n_sims: number;
  removed_patch_ids: string[];
  seed: number;
}

export interface ForecastGrid {
  crs: "EPSG:26986";
  origin: [number, number];
  cell_m: number;
  width: number;
  height: number;
}

export interface ForecastLayer {
  year: number;
  p_invaded_png_b64: string;
  expected_invaded_m2: number;
  ci90_m2: [number, number];
  se_m2: number;
}

export interface LocalForecastResponse {
  property_id: string;
  grid: ForecastGrid;
  bounds: [number, number, number, number];
  corners: [LngLat, LngLat, LngLat, LngLat];
  base_year: number;
  layers: ForecastLayer[];
  per_patch_seed_shadow_m2: Record<string, number>;
  per_patch_prevented_m2: Record<string, number[]>;
  per_patch_removal_method?: Record<string, RemovalMethod>;
  patches: { id: string; species: string; cells: number; removed: boolean; removal_method?: RemovalMethod }[];
  skipped_patches: { id: string; species: string; reason: string }[];
  removed_patch_ids: string[];
  n_sims: number;
  seed: number;
  habitat_source: "sdm" | "rules" | "best";
  species_sources?: Record<string, "sdm" | "rules">;
}

export type RemovalMethod = "cut" | "pull" | "treat";

export type VolunteerSkill = "hand_pull" | "cut" | "herbicide_licensed";

export interface Volunteer {
  id: string;
  name: string;
  skills: VolunteerSkill[];
  start_node?: string;
}

export interface PlanRequest {
  property_ids: string[];
  date: string;
  volunteers: Volunteer[];
  minutes_available: number;
  objective: "prevented_spread";
  grouping?: { min_size?: number; max_size?: number; groups?: { id?: string; name?: string; volunteer_ids: string[] }[] };
}

export interface PlanTotals {
  value_m2: number;
  tasks_assigned: number;
  work_min: number;
  effort_person_min: number;
  walk_min: number;
  wait_min: number;
  walk_m: number;
  loading_min: number;
  end_min: number;
  person_min_on_site: number;
  idle_person_min: number;
  utilization: number;
}

export interface PlanStop {
  patch_id: string;
  patch_ids?: string[];
  species: string;
  node_id: string;
  arrive_min: number;
  start_min: number;
  work_min: number;
  depart_min: number;
  value_m2: number;
  access_min: number;
  effort_person_min: number;
  workers: number;
}

export interface PlanRouteMember {
  volunteer_id: string;
  name: string;
}

export interface PlanRoute {
  group_id: string;
  group_name: string;
  members: PlanRouteMember[];
  start_node: string;
  end_node: string;
  minutes_available: number;
  stops: PlanStop[];
  return_min: number;
  path: LineString;
  totals: PlanTotals;
}

export interface PlanSite {
  node_id: string;
  people: number;
  last_return_min: number;
  loading_min: number;
  loading_person_min: number;
  end_min: number;
  minutes_available: number;
}

export interface PlanGroupingOption {
  group_sizes: number[];
  feasible: boolean;
  value_m2: number;
  end_min: number;
  person_min_on_site: number;
  chosen: boolean;
}

export interface PlanDay {
  end_min: number;
  people: number;
  groups: number;
  sites: PlanSite[];
  grouping: { source: "auto" | "given"; min_size: number; max_size: number; options: PlanGroupingOption[] };
}

export interface UnassignedTask {
  patch_id: string;
  patch_ids?: string[];
  species: string;
  value_m2: number;
  reason: "no_qualified_volunteer" | "out_of_reach" | "not_selected";
}

export type BaselineRule = "largest_first" | "nearest_first" | "random";

export interface BaselineDetail {
  prevented_m2_5yr: number;
  ci90: [number, number];
  prevented_m2_5yr_additive: number;
  selected_patch_ids: string[];
  totals: PlanTotals;
  advantage_m2: number;
  advantage_ci90: [number, number];
  p_plan_better: number;
  matches_planner: boolean;
}

export interface PlanMetrics {
  prevented_m2_5yr: number;
  ci90: [number, number];
  prevented_m2_5yr_additive: number;
  totals: PlanTotals;
  baselines: Record<BaselineRule, number>;
  baseline_details: Record<BaselineRule, BaselineDetail>;
  solver: { score: string; feasible: boolean; candidate_tasks: number; time_limit_s: number; solve_ms: number };
  evaluation: { method: string; n_sims: number; seed: number; horizon_years: number };
}

export interface PlanTask {
  patch_id: string;
  patch_ids?: string[];
  property_id: string;
  species: string;
  node_id: string;
  effort_person_min: number;
  access_min: number;
  handling_min: number;
  drag_person_min: number;
  haul_loads: number;
  carry_person_min: number;
  carry_m: number | null;
  max_workers: number;
  dumpster_person_min: number;
  value_m2: number;
  removal_method: RemovalMethod;
  required_skill: VolunteerSkill | null;
  area_m2: number;
  area_source: "measured" | "polygon" | "default";
}

export interface PlanResponse {
  selected_patch_ids: string[];
  routes: PlanRoute[];
  day: PlanDay;
  unassigned: UnassignedTask[];
  metrics: PlanMetrics;
  tasks: PlanTask[];
  trailhead: string;
  volunteer_property_ids: Record<string, string | null>;
  date: string | null;
  warnings: string[];
}

export interface ApiError {
  error: string;
  message: string;
  problems?: string[];
}
