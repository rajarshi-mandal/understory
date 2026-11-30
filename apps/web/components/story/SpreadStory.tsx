"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import type { ViewBox } from "@/lib/story";
import { Counter } from "@/components/ui/Counter";
import { Figures } from "@/components/ui/Figures";
import { useActive } from "@/lib/hooks/use-active";
import type { StoryEnding } from "@/lib/data/read-story";
import { MA_TOWN_COUNT, type StoryData } from "@/lib/story";
import { cohortRanks, litInYear, MassMap, riskFill, type MapMode } from "./MassMap";
import { SightingsChart } from "./SightingsChart";

interface Step {
  from: number;
  to: number;
  mode: MapMode;
  kicker?: string;
  title: string;
  body: string;
  height: string;
}

const STEPS: Step[] = [
  {
    from: 2020,
    to: 2023,
    mode: "spread",
    kicker: "2020 – 2023",
    title: "Hitchhikers",
    body: "The state lists a town once its inspectors confirm spotted lanternflies there. The first finds were single insects, carried in as egg masses on vehicles and freight. Then, Fitchburg became the first town where they were breeding. By the end of 2023, 27 towns were listed, yet only 12 sightings were posted to iNaturalist that year.",
    height: "min-h-[150svh]",
  },
  {
    from: 2024,
    to: 2026,
    mode: "spread",
    kicker: "2024 – 2026",
    title: "Half the state",
    body: "Then, the population exploded with 33 new towns in 2024 and 65 in 2025, including Lexington. Today, 180 of Massachusetts’ 351 cities and towns are listed. This is an epidemic curve, drawn on a map.",
    height: "min-h-[135svh]",
  },
  {
    from: 2026,
    to: 2026,
    mode: "district",
    kicker: "5th Congressional District",
    title: "Close to home",
    body: "22 of the district’s 23 cities and towns are infested, with Bedford being the only one not yet listed.",
    height: "min-h-[92svh] lg:min-h-[80svh]",
  },
  {
    from: 2026,
    to: 2026,
    mode: "forecast",
    title: "Predictions",
    body: "Bedford has a 69% chance that the state lists it as infested in 2027, which is third highest on Understory’s forecast. Statewide, the model expects about 32 new towns. Fit only to the listings through 2025, it ranked the 55 towns first listed in 2026 with an AUC of 0.90.",
    height: "min-h-[92svh] lg:min-h-[80svh]",
  },
];

const ACTIVATION_LINE = { mobile: 0.72, desktop: 0.5 };

function useStepProgress(steps: RefObject<(HTMLLIElement | null)[]>) {
  const [state, setState] = useState({ active: -1, progress: 0 });
  useEffect(() => {
    let frame = 0;
    const measure = () => {
      frame = 0;
      const wide = matchMedia("(min-width: 1024px)").matches;
      const line = innerHeight * (wide ? ACTIVATION_LINE.desktop : ACTIVATION_LINE.mobile);
      let active = -1;
      let progress = 0;
      steps.current.forEach((element, i) => {
        const rect = element?.getBoundingClientRect();
        if (rect && rect.top <= line) {
          active = i;
          progress = Math.round(Math.min(1, (line - rect.top) / rect.height) * 1000) / 1000;
        }
      });
      setState((prev) => (prev.active === active && prev.progress === progress ? prev : { active, progress }));
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(measure);
    };
    schedule();
    addEventListener("scroll", schedule, { passive: true });
    addEventListener("resize", schedule);
    return () => {
      cancelAnimationFrame(frame);
      removeEventListener("scroll", schedule);
      removeEventListener("resize", schedule);
    };
  }, [steps]);
  return state;
}

const formatCount = new Intl.NumberFormat("en-US");

const OPEN_GROUND_MID_X = 296;
const box = (w: number, y: number, h: number) => ({ x: OPEN_GROUND_MID_X - w / 2, y, w, h });
const CHART_BOX = box(350, 360, 250);
const chartBox = (scale: number) => (scale < 0.6 ? box(420, 356, 258) : CHART_BOX);

function useDrawnRect(ref: RefObject<HTMLDivElement | null>, viewBox: ViewBox | undefined) {
  const [rect, setRect] = useState<{ x: number; y: number; scale: number } | null>(null);
  useEffect(() => {
    const element = ref.current;
    if (!element || !viewBox) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      const scale = Math.min(width / viewBox[2], height / viewBox[3]);
      setRect({ x: (width - viewBox[2] * scale) / 2, y: (height - viewBox[3] * scale) / 2, scale });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, viewBox]);
  return rect;
}

export function SpreadStory({ ending }: { ending: StoryEnding }) {
  const [data, setData] = useState<StoryData | null>(null);
  const stepRefs = useRef<(HTMLLIElement | null)[]>([]);
  const sectionRef = useRef<HTMLElement>(null);
  const onScreen = useActive(sectionRef);
  const { active, progress } = useStepProgress(stepRefs);
  const mapBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/data/story/ma-slf.json", { signal: controller.signal })
      .then((response) => response.json() as Promise<StoryData>)
      .then(setData)
      .catch((error: unknown) => {
        if (!controller.signal.aborted) console.error("Story map data failed to load", error);
      });
    return () => controller.abort();
  }, []);

  const step = STEPS[Math.max(active, 0)];
  const spread = step.mode === "spread";
  const district = step.mode === "district";
  const forecast = step.mode === "forecast";
  const t = active < 0 ? step.from : step.from + progress * (step.to - step.from + 1);
  const year = Math.min(step.to, Math.floor(t));
  const frac = !spread ? 1 : active < 0 ? 0 : Math.min(1, t - year);
  const cohorts = useMemo(() => (data ? cohortRanks(data.towns) : null), [data]);
  const townsListed = data && cohorts ? (data.townsByYear[year - 1] ?? 0) + litInYear(cohorts.sizes, year, frac) : 0;
  const sightings = Math.floor(frac * (data?.sightingsByYear[year] ?? 0));
  const unlisted = data?.towns.find((t) => t.ma05 && t.pNext !== undefined);
  const counts = data && cohorts ? { year, towns: townsListed, sightings } : ending;
  const frame = useDrawnRect(mapBoxRef, data?.viewBox);
  const chart = frame && chartBox(frame.scale);

  return (
    <section
      ref={sectionRef}
      id="outbreak"
      aria-labelledby="outbreak-title"
      data-paused={onScreen ? undefined : ""}
      className="relative scroll-mt-16"
    >
      <header className="mx-auto max-w-[90rem] px-4 pt-24 pb-8 sm:px-6 lg:px-10 lg:pt-32">
        <h2
          id="outbreak-title"
          className="font-display text-[clamp(2.3rem,5.4vw,5.6rem)] leading-[0.95] tracking-[-0.035em] text-balance"
        >
          Spotted lanternflies in Massachusetts
        </h2>
        <p className="mt-8 text-[1.1rem] leading-relaxed text-fg-muted lg:text-[1.25rem]">
          The spotted lanternfly (<i>Lycorma delicatula</i>) is a planthopper from East Asia that feeds on more than 70
          kinds of plants. Its favorite is tree of heaven, one of the invasive plants that Lexington’s stewards clear. It
          lays its eggs on almost anything and reached Massachusetts in 2020. Scroll to watch it spread, town by town.
        </p>
      </header>

      <div className="relative mx-auto max-w-[90rem] px-4 sm:px-6 lg:grid lg:grid-cols-[minmax(0,25rem)_minmax(0,1fr)] lg:gap-14 lg:px-10">
        <div className="sticky top-0 flex h-[100svh] flex-col self-start pt-[4.5rem] pb-4 lg:order-2 lg:pb-8">
          <div className="flex items-start justify-between gap-6">
            <AnimatePresence mode="wait" initial={false}>
              {forecast ? (
                <motion.div key="forecast" {...fade} className="flex gap-8 sm:gap-12">
                  <div>
                    <p className="eyebrow">{unlisted?.name ?? "Bedford"}, {data?.forecast.year ?? 2027}</p>
                    <p className="font-mono tabular mt-1 text-[clamp(2.4rem,6vw,4.5rem)] leading-none tracking-[-0.05em] text-map-new">
                      <Counter value={Math.round((unlisted?.pNext ?? 0) * 100)} />
                      <span className="text-[0.5em] tracking-normal">%</span>
                    </p>
                  </div>
                  <div>
                    <p className="eyebrow">New towns expected</p>
                    <p className="font-mono tabular mt-1 text-[clamp(2.4rem,6vw,4.5rem)] leading-none tracking-[-0.05em]">
                      <Counter value={data?.forecast.expectedNew ?? 0} />
                    </p>
                  </div>
                </motion.div>
              ) : district ? (
                <motion.div key="district" {...fade}>
                  <p className="eyebrow">Cities and towns infested</p>
                  <p className="font-mono tabular mt-1 text-[clamp(2.4rem,6vw,4.5rem)] leading-none tracking-[-0.05em]">
                    {data ? data.district.infested : 22}
                    <span className="text-fg-faint">/{data ? data.district.towns : 23}</span>
                  </p>
                </motion.div>
              ) : (
                <motion.div key="spread" {...fade} className="flex gap-8 sm:gap-12">
                  <div>
                    <p className="eyebrow">Towns with lanternflies</p>
                    <p className="font-mono tabular mt-1 text-[clamp(2.4rem,6vw,4.5rem)] leading-none tracking-[-0.05em]">
                      <Figures>{formatCount.format(counts.towns)}</Figures>
                      <span className="ml-1 align-top text-[0.32em] tracking-normal text-fg-faint">/{MA_TOWN_COUNT}</span>
                    </p>
                  </div>
                  <div>
                    <p className="eyebrow">Sightings in {counts.year}</p>
                    <p className="font-mono tabular mt-1 text-[clamp(2.4rem,6vw,4.5rem)] leading-none tracking-[-0.05em] text-map-new">
                      <Figures>{formatCount.format(counts.sightings)}</Figures>
                    </p>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
            <p className="font-display hidden text-[clamp(2.4rem,5vw,4rem)] leading-none tracking-[-0.03em] text-fg-faint sm:block">
              {forecast ? (data?.forecast.year ?? 2027) : counts.year}
            </p>
          </div>

          <div
            ref={mapBoxRef}
            style={data ? ({ "--map-aspect": `${data.viewBox[2]} / ${data.viewBox[3]}` } as React.CSSProperties) : undefined}
            className="relative mt-4 aspect-(--map-aspect) w-full overflow-hidden [--map-aspect:1.6] lg:aspect-auto lg:min-h-0 lg:flex-1"
          >
            <div className="absolute inset-0 [mask-image:linear-gradient(to_right,transparent,black_4%,black_96%,transparent),linear-gradient(to_bottom,transparent,black_4%,black_96%,transparent)] [mask-composite:intersect]">
              {data ? (
                <MassMap data={data} year={year} frac={frac} mode={step.mode} />
              ) : (
                <div className="grid size-full place-items-center">
                  <p className="eyebrow animate-pulse normal-case tracking-[0.04em]">Loading map</p>
                </div>
              )}
            </div>
            {data && frame && chart ? (
              <div
                className="pointer-events-none absolute transition-opacity duration-500"
                style={{
                  left: frame.x + chart.x * frame.scale,
                  top: frame.y + chart.y * frame.scale,
                  opacity: spread ? 1 : 0,
                }}
              >
                <SightingsChart
                  years={data.years}
                  counts={data.sightingsByYear}
                  activeYear={year}
                  activeCount={sightings}
                  width={chart.w * frame.scale}
                  height={chart.h * frame.scale}
                />
              </div>
            ) : null}
            {data && frame && chart ? (
              <div
                aria-hidden={!forecast}
                className="pointer-events-none absolute flex flex-col items-center text-center text-[0.8rem] text-fg-muted transition-opacity duration-500"
                style={{
                  left: frame.x + chart.x * frame.scale,
                  top: frame.y + chart.y * frame.scale,
                  width: chart.w * frame.scale,
                  opacity: forecast ? 1 : 0,
                }}
              >
                <p>Chance of arrival in {data.forecast.year}</p>
                <div className="mt-2 flex items-center gap-2 font-mono text-[0.68rem]">
                  0%
                  <span
                    className="h-2.5 w-32 rounded-full"
                    style={{ background: `linear-gradient(90deg, ${[0, 0.05, 0.15, 0.3, 0.5, 0.75, 1].map(riskFill).join(", ")})` }}
                  />
                  100%
                </div>
                <p className="mt-2 flex items-center gap-2">
                  <span className="size-3 rounded-[3px] bg-[var(--map-listed)]" /> Already listed
                </p>
                <p className="eyebrow mt-3 hidden text-fg-faint normal-case tracking-[0.04em] lg:block">
                  Forecast from Understory’s
                  <br />
                  Bayesian hazard model
                </p>
              </div>
            ) : null}
          </div>

          <div aria-hidden={forecast} className={`mt-4 transition-opacity duration-500 ${forecast ? "opacity-0" : ""}`}>
            <ul className="hidden grid-cols-2 gap-x-8 gap-y-1.5 text-[0.8rem] text-fg-muted lg:grid">
              <li className="flex items-center gap-2.5">
                <span className="size-3 rounded-[3px] bg-map-settled" /> Infested earlier
              </li>
              <li className="flex items-center gap-2.5">
                <span className="size-3 rounded-[3px] bg-map-new" /> Infested this year
              </li>
              <li className="flex items-center gap-2.5">
                <span className="size-3 rounded-[3px] border border-map-new bg-[repeating-linear-gradient(45deg,var(--map-new)_0_1px,transparent_1px_3px)]" />
                Single insect found
              </li>
              <li className="flex items-center gap-2.5">
                <span className="grid size-3 place-items-center rounded-[3px] bg-map-settled">
                  <span className="size-1.5 rounded-full bg-[var(--map-dot)]" />
                </span>
                iNaturalist sighting
              </li>
            </ul>
            <p className="eyebrow mt-3 hidden text-fg-faint normal-case tracking-[0.04em] lg:block">Data from Massachusetts Department of Agricultural Resources</p>
          </div>
        </div>

        <ol className="relative -mt-[100svh] lg:order-1 lg:mt-0">
          {STEPS.map((s, i) => (
            <li
              key={s.title}
              ref={(element) => {
                stepRefs.current[i] = element;
              }}
              data-step={i}
              className={`flex ${s.height} items-end pb-[7svh] lg:items-start lg:pb-0`}
            >
              <article
                className={`w-full transition-opacity duration-500 max-lg:glass max-lg:sticky max-lg:bottom-[7svh] max-lg:rounded-2xl max-lg:p-5 lg:sticky lg:top-[30svh] ${
                  i === active ? "opacity-100" : "lg:opacity-30"
                }`}
              >
                {s.kicker ? <p className="eyebrow mb-3 text-map-new">{s.kicker}</p> : null}
                <h3 className="font-display text-[clamp(1.7rem,3vw,2.6rem)] leading-[1.02] tracking-[-0.025em] text-balance">
                  {s.title}
                </h3>
                <p className="mt-4 text-[1rem] leading-relaxed text-fg-muted lg:text-[1.075rem]">{s.body}</p>
                {s.mode === "forecast" && data ? <RiskList data={data} /> : null}
              </article>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

const fade = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -8 },
  transition: { duration: 0.3 },
} as const;

function RiskList({ data }: { data: StoryData }) {
  const ranked = data.towns.filter((t) => t.pNext !== undefined).toSorted((a, b) => b.pNext! - a.pNext!);
  const shown = ranked.slice(0, 5);
  for (const t of ranked) if (t.ma05 && !shown.includes(t)) shown.push(t);
  return (
    <ol className="mt-6 hidden space-y-2 border-t border-hairline pt-4 font-mono text-[0.72rem] sm:block">
      {shown.map((t) => (
        <li key={t.name} className="grid grid-cols-[1.4rem_7.5rem_1fr_2.6rem] items-center gap-2">
          <span className="text-fg-faint">{ranked.indexOf(t) + 1}</span>
          <span className={t.ma05 ? "text-fg" : "text-fg-muted"}>{t.name}</span>
          <span className="h-1.5 overflow-hidden rounded-full bg-hairline">
            <span className="block h-full rounded-full" style={{ width: `${t.pNext! * 100}%`, background: riskFill(t.pNext!) }} />
          </span>
          <span className="tabular text-right">{Math.round(t.pNext! * 100)}%</span>
        </li>
      ))}
    </ol>
  );
}
