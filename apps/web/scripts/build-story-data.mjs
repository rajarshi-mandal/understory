import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { toMassStatePlane } from "../lib/geo/massStatePlane.ts";

const APP_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = resolve(APP_ROOT, "../..");
const INPUT_DIR = resolve(REPO_ROOT, "data/external/regional");
const FORECAST_FILE = resolve(REPO_ROOT, "data/processed/regional/towns_forecast.geojson");
const FORECAST_SUMMARY_FILE = resolve(REPO_ROOT, "research/invasion/results/summary.json");
const OUT_FILE = resolve(APP_ROOT, "public/data/story/ma-slf.json");

const SNAPSHOT = "2026-10-12";
const FRAME_WIDTH = 1000;
const FRAME_PAD = 6;
const TOLERANCE_PX = 0.15;
const MIN_RING_AREA_PX = 0.35;
const MAX_SIGHTING_ACCURACY_M = 5000;
const FIRST_YEAR = 2020;
const LAST_YEAR = 2026;

const MA05_FULL = new Set([
  "ARLINGTON", "BELMONT", "FRAMINGHAM", "LEXINGTON", "LINCOLN", "MALDEN", "MAYNARD",
  "MEDFORD", "MELROSE", "NATICK", "REVERE", "STONEHAM", "SUDBURY", "WALTHAM",
  "WATERTOWN", "WAYLAND", "WESTON", "WINCHESTER", "WINTHROP", "WOBURN",
]);
const MA05_PARTIAL = new Set(["BEDFORD", "CAMBRIDGE", "WELLESLEY"]);

const readJson = (name) => JSON.parse(readFileSync(resolve(INPUT_DIR, name), "utf8"));

let towns, mdar, inat, townForecast, forecastSummary;
try {
  towns = readJson("ma_towns_generalized.geojson");
  mdar = readJson(`mdar_slf_towns_${SNAPSHOT}.geojson`);
  inat = readJson(`inat_slf_ma_${SNAPSHOT}.json`);
  townForecast = JSON.parse(readFileSync(FORECAST_FILE, "utf8"));
  forecastSummary = JSON.parse(readFileSync(FORECAST_SUMMARY_FILE, "utf8"));
} catch (error) {
  console.error(`Missing input: ${error.message}`);
  process.exit(1);
}

const projectedTowns = towns.features.map((feature) => ({
  name: feature.properties.TOWN,
  county: feature.properties.COUNTY,
  polygons: (feature.geometry.type === "Polygon"
    ? [feature.geometry.coordinates]
    : feature.geometry.coordinates
  ).map((polygon) => polygon.map((ring) => ring.map(toMassStatePlane))),
}));

let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
for (const town of projectedTowns) {
  for (const ring of town.polygons.flat()) {
    for (const [x, y] of ring) {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minY = Math.min(minY, y); maxY = Math.max(maxY, y);
    }
  }
}
const scale = (FRAME_WIDTH - 2 * FRAME_PAD) / (maxX - minX);
const frameHeight = Math.ceil((maxY - minY) * scale + 2 * FRAME_PAD);
const toFrame = ([x, y]) => [FRAME_PAD + (x - minX) * scale, FRAME_PAD + (maxY - y) * scale];

function segmentDistanceSq([px, py], [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay;
  const lengthSq = dx * dx + dy * dy;
  const u = lengthSq === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / lengthSq));
  const qx = ax + u * dx - px, qy = ay + u * dy - py;
  return qx * qx + qy * qy;
}

function douglasPeucker(points, toleranceSq) {
  const keep = new Uint8Array(points.length);
  keep[0] = keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [first, last] = stack.pop();
    let worst = 0, index = -1;
    for (let i = first + 1; i < last; i++) {
      const d = segmentDistanceSq(points[i], points[first], points[last]);
      if (d > worst) { worst = d; index = i; }
    }
    if (worst > toleranceSq) {
      keep[index] = 1;
      stack.push([first, index], [index, last]);
    }
  }
  return points.filter((_, i) => keep[i]);
}

function simplifyRing(ring) {
  if (ring.length <= 5) return ring;
  let far = 0, farDist = -1;
  for (let i = 1; i < ring.length - 1; i++) {
    const d = (ring[i][0] - ring[0][0]) ** 2 + (ring[i][1] - ring[0][1]) ** 2;
    if (d > farDist) { farDist = d; far = i; }
  }
  const tol = TOLERANCE_PX ** 2;
  const a = douglasPeucker(ring.slice(0, far + 1), tol);
  const b = douglasPeucker(ring.slice(far), tol);
  return [...a, ...b.slice(1)];
}

function ringArea(ring) {
  let sum = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    sum += (ring[j][0] + ring[i][0]) * (ring[j][1] - ring[i][1]);
  }
  return sum / 2;
}

function ringCentroid(ring) {
  let a = 0, cx = 0, cy = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const cross = ring[j][0] * ring[i][1] - ring[i][0] * ring[j][1];
    a += cross;
    cx += (ring[j][0] + ring[i][0]) * cross;
    cy += (ring[j][1] + ring[i][1]) * cross;
  }
  return [cx / (3 * a), cy / (3 * a)];
}

const tenths = (v) => Math.round(v * 10);
const formatTenths = (t) => (t % 10 === 0 ? String(t / 10) : (t / 10).toFixed(1)).replace(/^(-?)0\./, "$1.");

function encodeRing(ring) {
  const pts = ring.map(([x, y]) => [tenths(x), tenths(y)]);
  let [px, py] = pts[0];
  const nums = [];
  for (let i = 1; i < pts.length - 1; i++) {
    const dx = pts[i][0] - px, dy = pts[i][1] - py;
    if (dx === 0 && dy === 0) continue;
    nums.push(formatTenths(dx), formatTenths(dy));
    [px, py] = pts[i];
  }
  const body = nums.reduce((s, n) => (s === "" || n.startsWith("-") ? s + n : `${s} ${n}`), "");
  return `M${formatTenths(pts[0][0])} ${formatTenths(pts[0][1])}l${body}z`;
}

const round1 = (v) => Math.round(v * 10) / 10;
const round3 = (v) => Math.round(v * 1000) / 1000;

function titleCase(name) {
  return name
    .toLowerCase()
    .replace(/[a-z]+/g, (word, offset) =>
      offset > 0 && (word === "by" || word === "the") ? word : word[0].toUpperCase() + word.slice(1),
    );
}

const firstListedYear = (value) => Math.min(...String(value).split(",").map((y) => Number(y.trim())));

const mdarByTown = new Map(
  mdar.features.map(({ properties: p }) => [
    p.TOWN,
    {
      year: firstListedYear(p.SLF_DateFound),
      status: /infested/i.test(p.SLF_Status) ? "infested" : "individual",
    },
  ]),
);

const nameKey = (name) => name.toUpperCase().replace(/[^A-Z]/g, "");

const nextYear = new Map(
  townForecast.features
    .filter(({ properties: p }) => p.status !== "infested")
    .map(({ properties: p }) => [nameKey(p.town), { p: round3(p.p_next_year), ci90: p.ci90.map(round3) }]),
);

const districtBox = [Infinity, Infinity, -Infinity, -Infinity];

const outTowns = projectedTowns.map((town) => {
  const rings = town.polygons
    .flat()
    .map((ring) => simplifyRing(ring.map(toFrame)))
    .filter((ring) => Math.abs(ringArea(ring)) >= MIN_RING_AREA_PX);
  const largest = rings.reduce((best, ring) => (Math.abs(ringArea(ring)) > Math.abs(ringArea(best)) ? ring : best));
  const slf = mdarByTown.get(town.name);
  const ma05 = MA05_FULL.has(town.name) ? "full" : MA05_PARTIAL.has(town.name) ? "partial" : undefined;
  const next = nextYear.get(nameKey(town.name));

  if (ma05) {
    for (const [x, y] of rings.flat()) {
      districtBox[0] = Math.min(districtBox[0], x);
      districtBox[1] = Math.min(districtBox[1], y);
      districtBox[2] = Math.max(districtBox[2], x);
      districtBox[3] = Math.max(districtBox[3], y);
    }
  }

  return {
    name: titleCase(town.name),
    county: titleCase(town.county),
    ...(slf && { year: slf.year, status: slf.status }),
    ...(ma05 && { ma05 }),
    ...(next && { pNext: next.p, pNextCi90: next.ci90 }),
    c: ringCentroid(largest).map(round1),
    d: rings.map(encodeRing).join(""),
  };
});

const unmatched = [...mdarByTown.keys()].filter((name) => !projectedTowns.some((t) => t.name === name));
if (unmatched.length) {
  console.error(`MDAR towns without geometry: ${unmatched.join(", ")}`);
  process.exit(1);
}
const unforecast = [...nextYear.keys()].filter((key) => !projectedTowns.some((t) => nameKey(t.name) === key));
if (unforecast.length) {
  console.error(`Forecast towns without geometry: ${unforecast.join(", ")}`);
  process.exit(1);
}

const sightingsByYear = {};
const sightings = [];
for (const obs of inat) {
  const year = Number(obs.observed_on?.slice(0, 4));
  if (!year) continue;
  sightingsByYear[year] = (sightingsByYear[year] ?? 0) + 1;
  const accurate = obs.positional_accuracy == null || obs.positional_accuracy <= MAX_SIGHTING_ACCURACY_M;
  if (obs.obscured || !accurate) continue;
  const [lat, lng] = obs.location.split(",").map(Number);
  const [x, y] = toFrame(toMassStatePlane([lng, lat]));
  sightings.push([round1(x), round1(y), year]);
}
sightings.sort((a, b) => a[2] - b[2]);

const years = Array.from({ length: LAST_YEAR - FIRST_YEAR + 1 }, (_, i) => FIRST_YEAR + i);
const townsByYear = Object.fromEntries(
  years.map((year) => [year, outTowns.filter((t) => t.year !== undefined && t.year <= year).length]),
);

const district = outTowns.filter((t) => t.ma05);

const output = {
  snapshot: SNAPSHOT,
  sources: {
    towns: "MassGIS municipalities (generalized)",
    slf: "Massachusetts Department of Agricultural Resources, spotted lanternfly town layer",
    sightings: "iNaturalist observations of Lycorma delicatula in Massachusetts",
    forecast: townForecast.metadata.model,
  },
  crs: "EPSG:26986",
  viewBox: [0, 0, FRAME_WIDTH, frameHeight],
  years,
  townsByYear,
  sightingsByYear,
  district: {
    towns: district.length,
    infested: district.filter((t) => t.status === "infested").length,
    box: districtBox.map(round1),
  },
  forecast: {
    year: townForecast.metadata.forecast_year,
    atRisk: forecastSummary.forecast_2027.towns_at_risk,
    expectedNew: Math.round(forecastSummary.forecast_2027.expected_new),
    newCi90: forecastSummary.forecast_2027.new_ci90,
    backtest: {
      auc: Math.round(forecastSummary.backtest.full_auc * 100) / 100,
      listed: forecastSummary.backtest.listed_2026,
      towns: forecastSummary.backtest.test_towns,
    },
  },
  towns: outTowns,
  sightings,
};

mkdirSync(dirname(OUT_FILE), { recursive: true });
const json = JSON.stringify(output);
writeFileSync(OUT_FILE, json);

console.log(`Wrote ${relative(APP_ROOT, OUT_FILE)} (${(json.length / 1024).toFixed(0)} KB)`);
console.log(`  towns listed by year: ${years.map((y) => `${y}:${townsByYear[y]}`).join(" ")}`);
console.log(`  sightings by year:    ${years.map((y) => `${y}:${sightingsByYear[y] ?? 0}`).join(" ")}`);
console.log(`  sighting dots:        ${sightings.length}`);
console.log(`  MA-05:                ${output.district.infested} of ${output.district.towns} infested`);
const { forecast } = output;
console.log(`  ${forecast.year} forecast:        ${forecast.expectedNew} new towns expected (90% ${forecast.newCi90.join("–")}) of ${forecast.atRisk} at risk`);
