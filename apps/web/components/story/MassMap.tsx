"use client";

import { motion } from "motion/react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import type { StoryData, StoryTown, ViewBox } from "@/lib/story";

export type MapMode = "spread" | "district" | "forecast";

const ANCHORS = new Set(["Boston", "Worcester", "Springfield", "Pittsfield", "New Bedford", "Lexington"]);
const DISTRICT_PADDING = 0.14;
const LABEL_SIZE = 9.5;
const FORECAST_LABELS = 3;
const MIN_LABEL_PX = 9;
const ANCHOR_PX = 11;
const DISTRICT_PX = 12;
const CHAR_EM = 0.6;
const DOT_PX = 2.3;
const DISTRICT_DOT_PX = 3.8;
const VIEW_TRANSITION = { duration: 1.5, ease: [0.65, 0, 0.35, 1] } as const;

function pathBounds(d: string): [number, number, number, number] {
  const tokens = d.match(/[MmLlZz]|-?(?:\d+\.?\d*|\.\d+)/g) ?? [];
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  let x = 0, y = 0, command = "M";
  for (let i = 0; i < tokens.length; ) {
    if (/[A-Za-z]/.test(tokens[i])) {
      command = tokens[i++];
      continue;
    }
    const a = Number(tokens[i++]), b = Number(tokens[i++]);
    if (command === "M" || command === "L") [x, y] = [a, b];
    else [x, y] = [x + a, y + b];
    if (command === "M") command = "L";
    if (command === "m") command = "l";
    x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
  }
  return [x0, y0, x1, y1];
}

interface DistrictLabel {
  town: StoryTown;
  x: number;
  y: number;
}

function districtLabels(towns: StoryTown[], pxPerUnit: number): DistrictLabel[] {
  const priority = (t: StoryTown) => (t.name === "Lexington" ? 2 : t.year ? 0 : 1);
  const ranked = towns
    .map((town) => ({ town, b: pathBounds(town.d) }))
    .sort((p, q) => priority(q.town) - priority(p.town) || (q.b[2] - q.b[0]) * (q.b[3] - q.b[1]) - (p.b[2] - p.b[0]) * (p.b[3] - p.b[1]));
  const placed: (DistrictLabel & { box: [number, number, number, number] })[] = [];
  const h = (DISTRICT_PX * 1.3) / pxPerUnit;
  for (const { town, b } of ranked) {
    const w = (CHAR_EM * DISTRICT_PX * town.name.length + 6) / pxPerUnit;
    if (priority(town) === 0 && (b[2] - b[0] < w || b[3] - b[1] < h * 1.6)) continue;
    const x = town.c[0];
    const y = town.name === "Lexington" ? town.c[1] - h : town.c[1];
    const box: [number, number, number, number] = [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
    if (placed.some(({ box: o }) => box[0] < o[2] && o[0] < box[2] && box[1] < o[3] && o[1] < box[3])) continue;
    placed.push({ town, x, y, box });
  }
  return placed;
}

export function cohortRanks(towns: StoryTown[]) {
  const ranks = new Map<string, number>();
  const sizes = new Map<number, number>();
  const earlier: StoryTown[] = [];
  const years = [...new Set(towns.flatMap((t) => (t.year ? [t.year] : [])))].sort();
  for (const year of years) {
    const cohort = towns.filter((t) => t.year === year);
    const frontDistance = (t: StoryTown) =>
      earlier.length ? Math.min(...earlier.map((e) => Math.hypot(e.c[0] - t.c[0], e.c[1] - t.c[1]))) : t.c[0];
    cohort
      .map((t) => ({ t, d: frontDistance(t) }))
      .sort((a, b) => a.d - b.d)
      .forEach(({ t }, i) => ranks.set(t.name, i));
    sizes.set(year, cohort.length);
    earlier.push(...cohort);
  }
  return { ranks, sizes };
}

export const litInYear = (sizes: Map<number, number>, year: number, frac: number) => Math.floor(frac * (sizes.get(year) ?? 0));

function districtViewBox([x0, y0, x1, y1]: StoryData["district"]["box"], frame: ViewBox): ViewBox {
  const aspect = frame[2] / frame[3];
  let w = (x1 - x0) * (1 + 2 * DISTRICT_PADDING);
  let h = (y1 - y0) * (1 + 2 * DISTRICT_PADDING);
  if (w / h < aspect) w = h * aspect;
  else h = w / aspect;
  return [(x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - h / 2, w, h];
}

export const riskFill = (p: number) => `color-mix(in oklab, var(--map-new) ${Math.round(Math.sqrt(p) * 100)}%, var(--map-land))`;

function townFill(town: StoryTown, year: number, listed: boolean, mode: MapMode) {
  if (mode === "forecast") return town.pNext === undefined ? "var(--map-listed)" : riskFill(town.pNext);
  if (mode === "district" && town.ma05 && !town.year) return "var(--map-clean)";
  if (!listed) return "var(--map-land)";
  if (town.status === "individual") return "url(#story-map-hatch)";
  return mode === "spread" && town.year === year ? "var(--map-new)" : "var(--map-settled)";
}

export const MassMap = memo(function MassMap({
  data,
  year,
  frac = 1,
  mode,
}: {
  data: StoryData;
  year: number;
  frac?: number;
  mode: MapMode;
}) {
  const cohorts = useMemo(() => cohortRanks(data.towns), [data.towns]);
  const lit = litInYear(cohorts.sizes, year, frac);
  const isListed = (town: StoryTown) =>
    town.year !== undefined && (town.year < year || (town.year === year && (cohorts.ranks.get(town.name) ?? 0) < lit));
  const district = useMemo(() => data.towns.filter((t) => t.ma05), [data.towns]);
  const zoomed = useMemo(() => districtViewBox(data.district.box, data.viewBox), [data.district.box, data.viewBox]);
  const zoom = data.viewBox[2] / zoomed[2];
  const sightingsByYear = useMemo(() => {
    const byYear = new Map<number, string[]>();
    for (const [x, y, observed] of data.sightings) byYear.set(observed, [...(byYear.get(observed) ?? []), `M${x} ${y}h0`]);
    return byYear;
  }, [data.sightings]);
  const sightingPath = useMemo(() => {
    let d = "";
    for (const [observed, marks] of sightingsByYear) {
      if (observed < year) d += marks.join("");
      else if (observed === year) d += marks.slice(0, Math.floor(frac * marks.length)).join("");
    }
    return d;
  }, [sightingsByYear, year, frac]);

  const svgRef = useRef<SVGSVGElement>(null);
  const [unitsPerPx, setUnitsPerPx] = useState(0);
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width && height) setUnitsPerPx(Math.max(data.viewBox[2] / width, data.viewBox[3] / height));
    });
    observer.observe(svg);
    return () => observer.disconnect();
  }, [data.viewBox]);
  const forecastLabelSize = Math.max(LABEL_SIZE, MIN_LABEL_PX * unitsPerPx);
  const pxPerUnit = unitsPerPx ? 1 / unitsPerPx : 1;

  const inDistrict = mode === "district";
  const forecasting = mode === "forecast";
  const scale = inDistrict ? zoom : 1;
  const lexington = data.towns.find((t) => t.name === "Lexington");
  const atRisk = useMemo(() => data.towns.filter((t) => t.pNext !== undefined).toSorted((a, b) => b.pNext! - a.pNext!), [data.towns]);
  const districtAtRisk = atRisk.filter((t) => t.ma05);
  const riskLabels = [...new Set([...atRisk.slice(0, FORECAST_LABELS), ...districtAtRisk])];
  const anchors = inDistrict || forecasting ? [] : data.towns.filter((t) => ANCHORS.has(t.name));
  const districtNames = useMemo(() => districtLabels(district, zoom * pxPerUnit), [district, zoom, pxPerUnit]);

  return (
    <motion.svg
      ref={svgRef}
      viewBox={data.viewBox.join(" ")}
      animate={{ viewBox: (inDistrict ? zoomed : data.viewBox).join(" ") }}
      transition={VIEW_TRANSITION}
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label={
        forecasting
          ? `Chance that each Massachusetts town not yet listed is listed in ${data.forecast.year}; about ${data.forecast.expectedNew} new towns expected.`
          : inDistrict
            ? `Massachusetts' 5th Congressional District: ${data.district.infested} of ${data.district.towns} cities and towns listed as infested.`
            : `Massachusetts towns with spotted lanternfly listed through ${year}: ${data.townsByYear[year]} of 351.`
      }
      className="size-full"
    >
      <defs>
        <pattern id="story-map-hatch" patternUnits="userSpaceOnUse" width="2.6" height="2.6" patternTransform="rotate(45)">
          <rect width="2.6" height="2.6" fill="var(--map-land)" />
          <line x1="0.6" y1="0" x2="0.6" y2="2.6" stroke="var(--map-new)" strokeWidth="0.9" />
        </pattern>
      </defs>

      <defs>
        <clipPath id="story-map-district">
          {district.map((t) => (
            <path key={t.name} d={t.d} />
          ))}
        </clipPath>
      </defs>

      <g
        fill="none"
        stroke="var(--accent)"
        strokeWidth={5}
        strokeLinejoin="round"
        className="transition-opacity duration-700"
        style={{ opacity: inDistrict ? 1 : forecasting ? 0.55 : 0 }}
      >
        {district.map((t) => (
          <path key={t.name} d={t.d} vectorEffect="non-scaling-stroke" />
        ))}
      </g>

      <g stroke="var(--map-edge)" strokeWidth={0.7} strokeLinejoin="round">
        {data.towns.map((town) => {
          return (
            <path
              key={town.name}
              d={town.d}
              fill={townFill(town, year, isListed(town), mode)}
              vectorEffect="non-scaling-stroke"
              style={{
                opacity: inDistrict && !town.ma05 ? 0.14 : 1,
                transition: "fill 260ms var(--ease-out-quint), opacity 900ms var(--ease-out-quint)",
              }}
            >
              <title>
                {forecasting && town.pNext !== undefined
                  ? `${town.name}: ${Math.round(town.pNext * 100)}% chance of being listed in ${data.forecast.year}`
                  : town.year
                    ? `${town.name}: listed ${town.year}`
                    : `${town.name}: not listed`}
              </title>
            </path>
          );
        })}
      </g>

      <g fill="none" stroke="var(--map-dot)" strokeLinecap="round">
        <motion.path
          d={sightingPath}
          initial={false}
          animate={{ strokeWidth: DOT_PX / (pxPerUnit * scale) }}
          transition={VIEW_TRANSITION}
          className="transition-opacity duration-700"
          style={{ opacity: forecasting ? 0 : inDistrict ? 0.14 : 1 }}
        />
        <motion.path
          d={sightingPath}
          clipPath="url(#story-map-district)"
          initial={false}
          animate={{ strokeWidth: DISTRICT_DOT_PX / (pxPerUnit * scale) }}
          transition={VIEW_TRANSITION}
          className="transition-opacity duration-700"
          style={{ opacity: inDistrict ? 1 : 0 }}
        />
      </g>

      <g fill="none" stroke="var(--fg)" strokeWidth={1.8} strokeLinejoin="round" className="transition-opacity duration-700" style={{ opacity: forecasting ? 1 : 0 }}>
        {districtAtRisk.map((t) => (
          <path key={t.name} d={t.d} vectorEffect="non-scaling-stroke" />
        ))}
      </g>

      <g
        className="pointer-events-none font-mono uppercase"
        fill="var(--fg)"
        stroke="var(--bg)"
        strokeWidth={3}
        paintOrder="stroke"
        strokeLinejoin="round"
      >
        {forecasting
          ? riskLabels.map((t) => {
              const district = t.ma05 !== undefined;
              return (
                <g key={t.name}>
                  <circle cx={t.c[0]} cy={t.c[1]} r={forecastLabelSize / 5} stroke="none" />
                  <text
                    x={t.c[0] + (district ? -0.5 : 0.5) * forecastLabelSize}
                    y={t.c[1]}
                    textAnchor={district ? "end" : "start"}
                    dominantBaseline="middle"
                    fontSize={forecastLabelSize * (district ? 1.3 : 1)}
                    letterSpacing="0.08em"
                    strokeWidth={forecastLabelSize / 3}
                    fontWeight={district ? 600 : 400}
                  >
                    {t.name} {Math.round(t.pNext! * 100)}%
                  </text>
                </g>
              );
            })
          : null}
      </g>

      <g className="pointer-events-none font-sans" fill="var(--fg)" stroke="var(--bg)" paintOrder="stroke" strokeLinejoin="round">
        {anchors.map((t) => (
          <text
            key={t.name}
            x={t.c[0]}
            y={t.name === "Lexington" ? t.c[1] - (ANCHOR_PX * 1.2) / pxPerUnit : t.c[1]}
            textAnchor="middle"
            dominantBaseline="middle"
            fontSize={ANCHOR_PX / pxPerUnit}
            strokeWidth={3 / pxPerUnit}
            fontWeight={t.name === "Lexington" ? 600 : 500}
          >
            {t.name}
          </text>
        ))}
      </g>
      {inDistrict ? (
        <motion.g
          className="pointer-events-none font-sans"
          paintOrder="stroke"
          strokeLinejoin="round"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 1.1, duration: 0.5 }}
        >
          {districtNames.map(({ town, x, y }) => {
            const listed = town.year !== undefined && town.status !== "individual";
            return (
              <text
                key={town.name}
                x={x}
                y={y}
                textAnchor="middle"
                dominantBaseline="middle"
                fontSize={DISTRICT_PX / (zoom * pxPerUnit)}
                strokeWidth={2.4 / (zoom * pxPerUnit)}
                fontWeight={town.name === "Lexington" || !listed ? 600 : 500}
                fill={listed ? "#fff" : "var(--fg)"}
                stroke={listed ? "rgb(45 8 15 / 0.45)" : "var(--bg)"}
              >
                {town.name}
              </text>
            );
          })}
        </motion.g>
      ) : null}

      {lexington && mode === "spread" ? (
        <g transform={`translate(${lexington.c[0]} ${lexington.c[1]})`}>
          <circle r={2.2 / scale} fill="var(--fg)" />
          <circle
            r={2.2 / scale}
            fill="none"
            stroke="var(--fg)"
            strokeWidth={1}
            vectorEffect="non-scaling-stroke"
            className="origin-center animate-[pulse-ring_2.6s_var(--ease-out-quint)_infinite] [transform-box:fill-box]"
          />
        </g>
      ) : null}
    </motion.svg>
  );
});
