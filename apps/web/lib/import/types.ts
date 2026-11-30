export type ImportStage = "receiving" | "decoding" | "grouping" | "classifying" | "ready";
export type SuggestedAction = "pull" | "dont_pull" | "inspect" | "other_invasive" | "uncalibrated";
export type ReviewStatus = "confirmed" | "corrected" | "labeled" | "unsure";
export type LabelSource =
  | "steward_confirmed"
  | "steward_corrected"
  | "steward_labeled"
  | "blind"
  | "unsure";
export type GroupFlag =
  | "no_gps"
  | "partial_gps"
  | "approx_location"
  | "no_time"
  | "outside_properties"
  | "wide_spread"
  | "label_conflict";

export interface ImportProgress {
  photos: number;
  decoded: number;
  failed: number;
  duplicates: number;
  ready: number;
  classified: number;
  grouped: number;
  eta_s: number | null;
}

export interface VisionStatus {
  state: "off" | "idle" | "starting" | "ready" | "failed";
  message: string | null;
  error: string | null;
  device?: string;
  model: ModelInfo | null;
}

export interface ModelInfo {
  name: string;
  label: string;
  checkpoint: string;
  temperature: number;
  deploy: {
    alpha: number;
    pull_threshold: number;
    qhat: number;
    calibration_n_nontarget?: number;
    pull_mode?: "pac" | "marginal";
    pac_delta?: number;
    marginal_pull_threshold?: number;
  } | null;
  decision_rule_version: number | null;
  device?: string;
}

export interface ImportPhoto {
  id: string;
  filename: string;
  folder: string | null;
  photographer: string;
  status: "pending" | "ready" | "failed" | "duplicate";
  error: string | null;
  duplicate_of: string | null;
  group_id: string | null;
  taken: string | null;
  time_source: "exif" | "exif_assumed_tz" | "none" | null;
  session: string | null;
  lat: number | null;
  lon: number | null;
  gps_accuracy_m: number | null;
  heading_deg: number | null;
  width: number | null;
  height: number | null;
  format: string | null;
  top1: { species: string; p: number } | null;
  thumb: string | null;
}

export interface Suggestion {
  top: { species: string; p: number }[];
  confidence: number;
  n_photos: number;
  n_classified: number;
  photo_top1: string[];
  model: string | null;
  decision:
    | { action: "uncalibrated"; label?: string }
    | {
        action: Exclude<SuggestedAction, "uncalibrated">;
        label?: string;
        alpha: number;
        tau: number;
        p_target: number;
        photos_passing: number;
        pred_set: string[];
        rule: string;
        photos_outside_gate?: number;
        reason?: "retake";
        retake?: { why: ("zoom" | "blur" | "zoom+blur")[]; hint: string };
      };
}

export interface Review {
  status: ReviewStatus;
  label: string | null;
  label_source: LabelSource;
  suggested: string | null;
  reviewed_at: string;
}

export interface Visit {
  group_id: string;
  import_id: string;
  import_name: string | null;
  session: string | null;
  start: string | null;
  start_local: string | null;
  thumb: string | null;
  label?: string | null;
}

export interface LinkHint {
  plant_id: string;
  number: number;
  group_id: string;
  session: string | null;
  start_local: string | null;
  import_name: string | null;
  distance_m: number;
  species: string | null;
  thumb: string | null;
}

export interface PlantGroup {
  id: string;
  ordinal: number;
  photo_ids: string[];
  plant_id: string;
  number: number;
  own_plant_id: string;
  own_number: number;
  link_source: "suggested" | "manual" | null;
  link_suggestion: LinkHint | null;
  visits: Visit[];
  session: string | null;
  tags: string[];
  start: string | null;
  start_local: string | null;
  end: string | null;
  photographer: string | null;
  location: { lat: number | null; lon: number | null; source: "gps" | "nearby_photo" | null; spread_m: number | null };
  property: { id: string; name: string; distance_m: number | null; source?: "gps" | "steward" | null } | null;
  suggestion: Suggestion | null;
  review: Review | null;
  notes: string;
  flags: GroupFlag[];
}

export interface ImportSummary {
  groups: number;
  reviewed: number;
  confirmed: number;
  corrected: number;
  labeled: number;
  unsure: number;
  linked: number;
  conflicts: number;
  photographers: Record<string, number>;
}

export interface CommittedPatch {
  id: string;
  species: string;
  property_id: string | null;
  plant_id: string;
  number: number;
  lon: number;
  lat: number;
  photos: number;
  created: boolean;
  forecast?: boolean;
}

export interface CommitSummary {
  committed_at: string;
  folder: string;
  labels_csv: string;
  rows: number;
  rows_in_file: number;
  plants: number;
  label_sources: Partial<Record<LabelSource, number>>;
  patches: CommittedPatch[];
  patches_removed: string[];
  skipped: { skipped: string; reason: string }[];
  warnings: string[];
  version?: number;
}

export interface ImportState {
  id: string;
  name: string;
  source: "upload" | "folder";
  folder: string | null;
  created_at: string;
  version: number;
  stage: ImportStage;
  progress: ImportProgress;
  vision: VisionStatus;
  model: ModelInfo | null;
  decision_rule_version: number;
  params: {
    cluster: { max_gap_s: number; max_dist_m: number; max_gap_no_gps_s: number };
    sessions: { name: string; start: string | null; end: string | null }[];
    link_radius_m: number;
    property_buffer_m: number;
  };
  condition_tags: string[];
  properties: { id: string; name: string }[];
  photos: ImportPhoto[];
  groups: PlantGroup[];
  summary: ImportSummary;
  committed_at: string | null;
  commit: CommitSummary | null;
}

export interface ImportStatus {
  id: string;
  version: number;
  stage: ImportStage;
  progress: ImportProgress;
  vision: VisionStatus;
}

export interface ImportListItem {
  id: string;
  name: string;
  source: "upload" | "folder";
  created_at: string;
  photos: number;
  plants: number;
  species?: number;
  taken_on?: string[];
  committed_at: string | null;
  version: number;
}

export interface GroupsReply {
  version: number;
  groups: PlantGroup[];
  summary: ImportSummary;
  removed: string[];
}
