import type { PlanResponse, PlanRoute, VolunteerSkill } from "@/lib/contracts";

export type Role = "steward" | "lead" | "coordinator";
export type WorkdayStatus = "draft" | "published" | "live" | "done";
export type TaskState = "pending" | "in_progress" | "done" | "skipped";
export type MessageKind = "text" | "help" | "found" | "status";
export type ReminderKind = "revisit_resprout" | "seasonal" | "fruiting";
export type ReminderStatus = "open" | "done" | "dismissed";

export interface Volunteer {
  id: string;
  name: string;
  role: Role;
  skills: VolunteerSkill[];
  color: string;
  active: boolean;
}

export interface CrewMember {
  id: string;
  name: string;
  role: Role;
  color: string;
  skills: VolunteerSkill[];
  sharing: boolean;
  assignment_seen_at: string | null;
}

export interface TaskStatus {
  workday_id: string;
  patch_id: string;
  volunteer_id: string;
  group_id?: string | null;
  status: TaskState;
  updated_at: string;
  visit_id: string | null;
  note: string | null;
  seq: number;
  started_at: string | null;
  done_at: string | null;
}

export interface PatchPoint {
  id: string;
  property_id: string | null;
  species: string;
  status: string;
  lon: number;
  lat: number;
  area_m2: number | null;
}

export interface Assignment {
  volunteer_id: string;
  group_id?: string | null;
  route: PlanRoute | null;
  tasks: TaskStatus[];
  patches: PatchPoint[];
}

export interface Workday {
  id: string;
  title: string;
  date: string;
  start_time: string;
  property_ids: string[];
  leader_id: string;
  volunteer_ids: string[];
  minutes_available: number;
  status: WorkdayStatus;
  plan: PlanResponse | null;
  join_code: string | null;
  created_at: string;
  published_at: string | null;
  started_at: string | null;
  ended_at: string | null;
  starts_at: string;
  ends_at: string;
  volunteers: CrewMember[];
  assignment: Assignment | null;
  demo: boolean;
}

export interface WorkdaySummary {
  ended_at: string;
  tasks_total: number;
  tasks_done: number;
  tasks_skipped: number;
  person_min_worked: number;
  walk_m: number;
  prevented_m2_done: number;
  prevented_m2_planned: number;
  prevented_m2_planned_joint: number | null;
  pings_deleted: number;
  per_volunteer: { volunteer_id: string; done: number; total: number; walk_m: number; time_on_site_min: number }[];
}

export interface WorkdayDetail extends Workday {
  tasks: TaskStatus[];
  patches: PatchPoint[];
  nodes: Record<string, [number, number]>;
  summary: WorkdaySummary | null;
  ended_by: "leader" | "auto" | null;
}

export interface LocationPing {
  workday_id: string;
  volunteer_id: string;
  lat: number;
  lon: number;
  accuracy_m: number;
  heading_deg: number | null;
  at: string;
}

export interface Message {
  id: string;
  workday_id: string;
  from_id: string;
  to_id: string | null;
  kind: MessageKind;
  body: string;
  photo_id: string | null;
  lat: number | null;
  lon: number | null;
  at: string;
  read_by: string[];
  photo_url: string | null;
}

export interface VolunteerProgress {
  volunteer_id: string;
  group_id?: string | null;
  done: number;
  total: number;
  last_seen_at: string | null;
  last_lat: number | null;
  last_lon: number | null;
  in_progress: number;
  sharing: boolean;
  walk_m: number;
}

export interface Progress {
  workday_id: string;
  tasks_total: number;
  tasks_done: number;
  tasks_in_progress: number;
  tasks_skipped: number;
  person_min_worked: number;
  walk_m: number;
  prevented_m2_done: number;
  prevented_m2_planned: number;
  prevented_m2_method: "additive";
  prevented_m2_planned_joint: number | null;
  prevented_m2_planned_joint_ci90: [number, number] | null;
  per_volunteer: VolunteerProgress[];
  per_group?: { group_id: string; volunteer_ids: string[]; done: number; total: number; in_progress: number }[];
  updated_at: string;
  status: WorkdayStatus;
}

export interface Reminder {
  id: string;
  patch_id: string;
  property_id: string | null;
  due_date: string;
  kind: ReminderKind;
  message: string;
  status: ReminderStatus;
  species: string;
  rule: string;
  source_visit_id: string | null;
  created_at: string;
  updated_at: string;
}

export type Demo<T> = T & { demo: boolean };

export interface WorkdayCreate {
  title?: string;
  date: string;
  start_time: string;
  property_ids: string[];
  leader_id: string;
  volunteer_ids: string[];
  minutes_available: number;
}
