const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export const formatNumber = (n: number) => integer.format(n);

export const M2_PER_ACRE = 4046.856;

export function formatAcreage(acres: number) {
  return `${acres < 10 ? acres.toFixed(1) : integer.format(acres)} acres`;
}

export const formatAcres = (m2: number) => formatAcreage(m2 / M2_PER_ACRE);

export const formatM2 = (m2: number) => `${integer.format(m2)} m²`;

const dateOnly = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
const local = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "America/New_York",
});

export function formatDate(iso: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(iso) ? dateOnly.format(new Date(iso)) : local.format(new Date(iso));
}

export function formatDays(days: readonly string[]) {
  const sorted = [...new Set(days)].sort();
  if (sorted.length <= 1) return sorted.length ? formatDate(sorted[0]) : "";
  const parts = sorted.map((day) => dateOnly.formatToParts(new Date(day)));
  const field = (p: Intl.DateTimeFormatPart[], type: string) => p.find((x) => x.type === type)?.value ?? "";
  const sameMonth = parts.every((p) => field(p, "month") === field(parts[0], "month") && field(p, "year") === field(parts[0], "year"));
  const list = (items: string[]) => (items.length > 1 ? `${items.slice(0, -1).join(", ")} & ${items.at(-1)}` : items[0]);
  return sameMonth
    ? `${field(parts[0], "month")} ${list(parts.map((p) => field(p, "day")))}, ${field(parts[0], "year")}`
    : list(sorted.map(formatDate));
}

export function formatLngLat([lng, lat]: readonly [number, number]) {
  return `${Math.abs(lat).toFixed(5)}° ${lat >= 0 ? "N" : "S"}, ${Math.abs(lng).toFixed(5)}° ${lng >= 0 ? "E" : "W"}`;
}
