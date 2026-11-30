import { existsSync } from "node:fs";
import { join } from "node:path";
import Image from "next/image";
import { DecisionBadge } from "@/components/ui/DecisionBadge";
import bittersweet from "@/public/photos/field/bittersweet-berries.jpg";

const fmt = (n: number) => n.toFixed(1);

function blobPath(cx: number, cy: number, r: number, seed: number) {
  const n = 10;
  const points = Array.from({ length: n }, (_, i) => {
    const a = (i / n) * Math.PI * 2;
    const k = 1 + 0.13 * Math.sin(3 * a + seed) + 0.08 * Math.cos(5 * a + seed * 1.7);
    return [cx + r * k * Math.cos(a), cy + r * k * Math.sin(a) * 0.68] as const;
  });
  let d = `M${fmt(points[0][0])} ${fmt(points[0][1])}`;
  for (let i = 0; i < n; i++) {
    const [p0, p1, p2, p3] = [-1, 0, 1, 2].map((o) => points[(i + o + n) % n]);
    d += `C${fmt(p1[0] + (p2[0] - p0[0]) / 6)} ${fmt(p1[1] + (p2[1] - p0[1]) / 6)} ${fmt(p2[0] - (p3[0] - p1[0]) / 6)} ${fmt(p2[1] - (p3[1] - p1[1]) / 6)} ${fmt(p2[0])} ${fmt(p2[1])}`;
  }
  return `${d}Z`;
}

export function SenseVisual() {
  return (
    <div className="@container relative aspect-[4/3] overflow-hidden rounded-2xl">
      <Image
        src={bittersweet}
        alt="Oriental bittersweet's orange husks and red berries along the vine at Wright Farm"
        sizes="(min-width: 1024px) 30vw, 100vw"
        placeholder="blur"
        className="size-full object-cover object-[50%_42%] transition-transform duration-[1.6s] ease-[var(--ease-out-quint)] group-data-[inview=true]:scale-105"
      />
      <svg viewBox="0 0 100 75" preserveAspectRatio="none" className="absolute inset-0 size-full" aria-hidden="true">
        <path
          d="M30 22h-6v6M70 22h6v6M30 53h-6v-6M70 53h6v-6"
          fill="none"
          stroke="white"
          strokeWidth="0.8"
          vectorEffect="non-scaling-stroke"
          className="opacity-0 transition-opacity delay-300 duration-700 group-data-[inview=true]:opacity-90"
        />
      </svg>
      <div className="glass absolute bottom-3 left-3 flex max-w-[calc(100%-1.5rem)] translate-y-3 items-center gap-3 rounded-full py-1.5 pr-1.5 pl-3.5 opacity-0 transition-[opacity,translate] delay-500 duration-700 ease-[var(--ease-out-quint)] group-data-[inview=true]:translate-y-0 group-data-[inview=true]:opacity-100">
        <p className="truncate text-[0.85rem] font-medium">
          Oriental bittersweet <span className="hidden font-normal text-fg-muted italic @min-[24rem]:inline">Celastrus orbiculatus</span>
        </p>
        <DecisionBadge action="pull" />
      </div>
    </div>
  );
}

const FORECAST_RINGS = [
  { r: 74, year: "2031", fill: "var(--color-inspect)", opacity: 0.16 },
  { r: 58, year: "2030", fill: "var(--color-tree-of-heaven)", opacity: 0.2 },
  { r: 44, year: "2029", fill: "var(--color-bittersweet)", opacity: 0.26 },
  { r: 31, year: "2028", fill: "var(--color-bittersweet)", opacity: 0.4 },
  { r: 19, year: "2027", fill: "var(--color-lanternfly)", opacity: 0.55 },
].map((ring, i) => ({ ...ring, d: blobPath(150 + ring.r * 0.42, 104 - ring.r * 0.1, ring.r, i * 1.3 + 0.4) }));

export function ForecastVisual() {
  return (
    <svg viewBox="54 10 264 173" className="aspect-[4/3] w-full rounded-2xl bg-bg-sunken" role="img" aria-label="A patch's forecast footprint growing from 2027 to 2031">
      {FORECAST_RINGS.map((ring, i) => (
        <path
          key={ring.year}
          d={ring.d}
          fill={ring.fill}
          fillOpacity={ring.opacity}
          stroke={ring.fill}
          strokeOpacity={0.5}
          strokeWidth={0.8}
          style={{ transformOrigin: "150px 104px", transitionDelay: `${(FORECAST_RINGS.length - i) * 160}ms` }}
          className="scale-50 opacity-0 transition-[scale,opacity] duration-1000 ease-[var(--ease-out-quint)] group-data-[inview=true]:scale-100 group-data-[inview=true]:opacity-100"
        />
      ))}
      <circle cx="150" cy="104" r="4.5" fill="var(--color-lanternfly)" stroke="var(--bg)" strokeWidth="1.5" />
      {FORECAST_RINGS.filter((_, i) => i % 2 === 0).map((ring) => (
        <text key={ring.year} x={150 + ring.r * 1.4 + 4} y={104 - ring.r * 0.1 + 3.5} className="fill-fg-muted font-mono text-[10px]">
          {ring.year}
        </text>
      ))}
    </svg>
  );
}

const TRAILS = [
  "M8 150C60 140 90 100 140 105S230 140 312 95",
  "M140 105C150 70 175 45 222 30",
  "M60 145C70 175 120 190 172 180",
];

const PATCHES = [
  { x: 52, y: 128, picked: true },
  { x: 118, y: 92, picked: true },
  { x: 205, y: 46, picked: true },
  { x: 96, y: 164, picked: true },
  { x: 150, y: 176, picked: true },
  { x: 178, y: 122, picked: true },
  { x: 250, y: 118, picked: true },
  { x: 288, y: 88, picked: false },
  { x: 236, y: 160, picked: false },
];

const ROUTES = [
  { color: "var(--route-1)", d: "M8 150C30 146 45 135 52 128C75 115 100 98 118 92C150 80 175 58 205 46", delay: 200, label: [213, 54] },
  {
    color: "var(--route-2)",
    d: "M8 150C40 152 70 160 96 164C115 172 135 178 150 176C165 160 170 135 178 122C200 125 230 122 250 118",
    delay: 500,
    label: [256, 135],
  },
] as const;

const CREW_PHOTO = "/photos/crew/workday-crew.jpg";
const hasCrewPhoto = existsSync(join(process.cwd(), "public", CREW_PHOTO));

export function PlanVisual() {
  if (!hasCrewPhoto) return <ControlVisual />;
  return (
    <div className="relative aspect-[4/3] overflow-hidden rounded-2xl bg-bg-sunken">
      <Image
        src={CREW_PHOTO}
        alt="Volunteers spread across a field, clearing invasive vines and brush at a stewardship workday"
        width={1600}
        height={1200}
        sizes="(min-width: 1024px) 30vw, 100vw"
        className="size-full object-cover transition-transform duration-[1.6s] ease-[var(--ease-out-quint)] group-data-[inview=true]:scale-105"
      />
    </div>
  );
}

export function ControlVisual() {
  return (
    <svg viewBox="0 0 320 210" className="aspect-[4/3] w-full rounded-2xl bg-bg-sunken" role="img" aria-label="Two groups of volunteers, each routed from the trailhead to the patches worth the most">
      {TRAILS.map((d) => (
        <path key={d} d={d} fill="none" stroke="var(--fg-faint)" strokeWidth="1" strokeDasharray="1 4" strokeLinecap="round" />
      ))}
      {ROUTES.map(({ color, d, delay }) => (
        <path
          key={d}
          d={d}
          pathLength={1}
          fill="none"
          stroke={color}
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeDasharray="1"
          strokeDashoffset="1"
          style={{ animationDelay: `${delay}ms` }}
          className="group-data-[inview=true]:animate-[draw_1.8s_var(--ease-in-out-quint)_forwards]"
        />
      ))}
      {PATCHES.map(({ x, y, picked }) =>
        picked ? (
          <circle key={`${x}-${y}`} cx={x} cy={y} r="3.8" fill="var(--fg)" stroke="var(--bg-sunken)" strokeWidth="1.2" />
        ) : (
          <circle key={`${x}-${y}`} cx={x} cy={y} r="3.2" fill="none" stroke="var(--fg-faint)" strokeWidth="1.1" />
        ),
      )}
      <g className="font-mono text-[10.5px]">
        {ROUTES.map(({ color, label: [x, y] }, i) => (
          <text
            key={color}
            x={x}
            y={y}
            fill={color}
            style={{ transitionDelay: `${ROUTES[i].delay + 1500}ms` }}
            className="tracking-[0.12em] opacity-0 transition-opacity duration-500 group-data-[inview=true]:opacity-100"
          >
            GROUP {i + 1}
          </text>
        ))}
        <circle cx="8" cy="150" r="4" fill="var(--fg)" />
        <text x="4" y="171" className="fill-fg-muted">TRAILHEAD</text>
        <text x="310" y="196" textAnchor="end" className="fill-fg-faint tracking-[0.12em]">
          6 VOLUNTEERS
        </text>
      </g>
    </svg>
  );
}
