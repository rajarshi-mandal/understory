import type { PlanResponse, PlanRoute } from "@/lib/contracts";
import type { CrewMember, Workday } from "./types";

const clockFormat = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/New_York" });
const dayFormat = new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
const weekdayFormat = new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" });
const longFormat = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

export const clockAt = (iso: string) => clockFormat.format(new Date(iso)).replace(/\s?[AP]M$/, "");

export const clockAm = (iso: string) => clockFormat.format(new Date(iso)).replace(/\s?([AP])M$/, (_, half: string) => ` ${half.toLowerCase()}m`);

export const DEMO_SPEED = 60;

export function onWorkdayClock(workday: Pick<Workday, "demo" | "starts_at" | "started_at">, iso: string): string {
  if (!workday.demo || !workday.started_at) return iso;
  return new Date(Date.parse(workday.starts_at) + (Date.parse(iso) - Date.parse(workday.started_at)) * DEMO_SPEED).toISOString();
}

export function clockRange(startsAt: string, endsAt: string) {
  const [from, to] = [clockAm(startsAt), clockAm(endsAt)];
  return from.slice(-2) === to.slice(-2) ? `${from.slice(0, -3)} to ${to}` : `${from} to ${to}`;
}

export const clockAfter = (startsAt: string, minutes: number) => clockAt(new Date(Date.parse(startsAt) + minutes * 60_000).toISOString());

export function roughClockAfter(startsAt: string, minutes: number) {
  const step = 5 * 60_000;
  return clockAt(new Date(Math.round((Date.parse(startsAt) + minutes * 60_000) / step) * step).toISOString());
}

export const dayLabel = (isoDate: string) => dayFormat.format(new Date(`${isoDate}T12:00:00Z`));

export function startMinutes(workday: Pick<Workday, "start_time">) {
  const [h, m] = workday.start_time.split(":").map(Number);
  return h * 60 + m;
}

export function ago(iso: string | null, now: number) {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (s < 5) return "just now";
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

export function daysUntil(due: string, today: string) {
  return Math.round((Date.parse(`${due}T12:00:00Z`) - Date.parse(`${today}T12:00:00Z`)) / 86_400_000);
}

export function dueLabel(due: string, today: string) {
  const days = daysUntil(due, today);
  if (days < -1) return `${-days} days overdue`;
  if (days === -1) return "Yesterday";
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days < 7) return weekdayFormat.format(new Date(`${due}T12:00:00Z`));
  return longFormat.format(new Date(`${due}T12:00:00Z`));
}

export function lexingtonToday(now = Date.now()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date(now));
}

export const formatCode = (code: string) => `${code.slice(0, 3)} ${code.slice(3)}`;

export interface CrewInfo extends CrewMember {
  index: number;
  color: string;
  hasRoute: boolean;
  groupId: string | null;
  groupName: string | null;
}

export function routeMembers(route: PlanRoute): { volunteer_id: string; name: string }[] {
  if (route.members) return route.members;
  const legacy = route as unknown as { volunteer_id: string; volunteer_name: string };
  return [{ volunteer_id: legacy.volunteer_id, name: legacy.volunteer_name }];
}

export const routeGroupId = (route: PlanRoute) => route.group_id ?? routeMembers(route)[0]?.volunteer_id ?? "";

export function crewOf(workday: Pick<Workday, "volunteers" | "plan"> | null): CrewInfo[] {
  if (!workday) return [];
  const routes = (workday.plan as PlanResponse | null)?.routes ?? [];
  const groupOf = new Map<string, { route: PlanRoute; index: number }>();
  routes.forEach((route, index) => routeMembers(route).forEach((m) => groupOf.set(m.volunteer_id, { route, index })));
  const order = routes.flatMap((r) => routeMembers(r).map((m) => m.volunteer_id));
  const rank = (id: string) => (order.includes(id) ? order.indexOf(id) : order.length + workday.volunteers.findIndex((v) => v.id === id));
  let loose = routes.length;
  return workday.volunteers
    .toSorted((a, b) => rank(a.id) - rank(b.id))
    .map((member, index) => {
      const group = groupOf.get(member.id);
      const slot = group ? group.index : loose++;
      return {
        ...member,
        index,
        color: `var(--route-${(slot % 6) + 1})`,
        hasRoute: Boolean(group?.route.stops.length),
        groupId: group ? routeGroupId(group.route) : null,
        groupName: group?.route.group_name ?? null,
      };
    });
}

export function resolveColor(css: string): string {
  const match = /^var\((--[\w-]+)\)$/.exec(css.trim());
  if (!match) return css;
  return getComputedStyle(document.documentElement).getPropertyValue(match[1]).trim() || "#8ec5ff";
}
