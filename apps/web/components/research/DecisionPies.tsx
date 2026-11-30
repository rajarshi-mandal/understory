import { formatNumber } from "@/lib/format";

type Decision = "pull" | "dont_pull" | "inspect" | "other_invasive";

const DECISIONS: { key: Decision; label: string; fill: string; swatch: string }[] = [
  { key: "pull", label: "Pull", fill: "fill-fg", swatch: "bg-fg" },
  { key: "dont_pull", label: "Don’t pull", fill: "fill-safe", swatch: "bg-safe" },
  { key: "inspect", label: "Inspect", fill: "fill-inspect", swatch: "bg-inspect" },
  { key: "other_invasive", label: "Other invasive", fill: "fill-other-invasive", swatch: "bg-other-invasive" },
];

const GROUPS: { name: string; photos: number; shares: Record<Decision, number> }[] = [
  {
    name: "Invasive targets",
    photos: 4733,
    shares: { pull: 0.925206000422565, dont_pull: 0.03126980773293894, inspect: 0.0329600676103951, other_invasive: 0.010564124234100993 },
  },
  {
    name: "Look-alikes",
    photos: 4494,
    shares: { pull: 0.01312861593235425, dont_pull: 0.9630618602581219, inspect: 0.009345794392523364, other_invasive: 0.014463729417000444 },
  },
  {
    name: "Other invasives",
    photos: 3221,
    shares: { pull: 0.010245265445513815, dont_pull: 0.035703197764669355, inspect: 0.009934802856255821, other_invasive: 0.944116733933561 },
  },
  {
    name: "Native plants",
    photos: 4539,
    shares: { pull: 0.003745318352059925, dont_pull: 0.981714033928178, inspect: 0.004406256884776382, other_invasive: 0.01013439083498568 },
  },
];

const percent = (share: number) => `${(share * 100).toFixed(1)}%`;

function point(turn: number, r: number) {
  const angle = 2 * Math.PI * turn - Math.PI / 2;
  return `${(50 + r * Math.cos(angle)).toFixed(3)} ${(50 + r * Math.sin(angle)).toFixed(3)}`;
}

function slices(shares: Record<Decision, number>) {
  const out = [];
  let from = 0;
  for (const decision of DECISIONS) {
    out.push({ ...decision, from, share: shares[decision.key] });
    from += shares[decision.key];
  }
  return out;
}

function Pie({ shares, label }: { shares: Record<Decision, number>; label: string }) {
  const r = 48;
  return (
    <svg viewBox="0 0 100 100" role="img" aria-label={label} className="size-24 shrink-0 sm:size-28">
      {slices(shares).map(({ key, fill, from, share }) => {
        if (share <= 0) return null;
        if (share >= 0.9999) return <circle key={key} cx="50" cy="50" r={r} className={fill} />;
        const large = share > 0.5 ? 1 : 0;
        return (
          <path
            key={key}
            d={`M50 50 L${point(from, r)} A${r} ${r} 0 ${large} 1 ${point(from + share, r)} Z`}
            className={`${fill} stroke-bg`}
            strokeWidth="0.8"
            strokeLinejoin="round"
          />
        );
      })}
    </svg>
  );
}

export function DecisionPies() {
  return (
    <div className="grid grid-cols-2 gap-x-5 gap-y-9 sm:gap-x-10 sm:gap-y-10">
      {GROUPS.map(({ name, photos, shares }) => (
        <div key={name} className="flex min-w-0 flex-col gap-4 sm:flex-row sm:items-center sm:gap-5">
          <Pie
            shares={shares}
            label={`${name}, ${formatNumber(photos)} photos: ${DECISIONS.map((d) => `${d.label} ${percent(shares[d.key])}`).join(", ")}.`}
          />
          <div className="min-w-0 flex-1">
            <p className="text-[0.95rem] leading-tight font-medium">{name}</p>
            <p className="mt-1 text-[0.75rem] text-fg-muted">{formatNumber(photos)} photos</p>
            <ul aria-hidden="true" className="mt-3 space-y-1.5">
              {DECISIONS.map(({ key, label, swatch }) => (
                <li key={key} className="flex items-center gap-2 text-[0.75rem] leading-none">
                  <span className={`size-2 shrink-0 rounded-full ${swatch}`} />
                  <span className="flex-1 text-fg-muted">{label}</span>
                  <span className="font-mono tabular">{percent(shares[key])}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      ))}
    </div>
  );
}
