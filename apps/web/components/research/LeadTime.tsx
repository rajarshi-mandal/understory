const ROWS = [
  { towns: 13, label: "Seen on iNaturalist first", dot: "bg-accent" },
  { towns: 61, label: "Same year", dot: "bg-fg/50" },
  { towns: 58, label: "Listed by the state first", dot: "bg-fg/22" },
  { towns: 33, label: "No iNaturalist sighting", dot: "border border-fg/35" },
];

export function LeadTime() {
  return (
    <ul className="space-y-6">
      {ROWS.map(({ towns, label, dot }) => (
        <li key={label}>
          <p className="flex items-baseline gap-2.5">
            <span className="font-display tabular text-[1.5rem] leading-none">{towns}</span>
            <span className="text-[0.85rem] text-fg-muted">{label}</span>
          </p>
          <div aria-hidden="true" className="mt-2.5 flex flex-wrap gap-[3px]">
            {Array.from({ length: towns }, (_, i) => (
              <span key={i} className={`size-2 rounded-full ${dot}`} />
            ))}
          </div>
        </li>
      ))}
    </ul>
  );
}
