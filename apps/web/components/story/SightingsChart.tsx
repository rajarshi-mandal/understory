const format = new Intl.NumberFormat("en-US");

export function SightingsChart({
  years,
  counts,
  activeYear,
  activeCount,
  width,
  height,
}: {
  years: number[];
  counts: Record<string, number>;
  activeYear: number;
  activeCount: number;
  width: number;
  height: number;
}) {
  const compact = width < 230;
  const font = compact ? 9 : 10;
  const title = compact ? "Sightings per year" : "iNaturalist sightings per year";
  const top = font * 2 + 10;
  const baseline = height - font - 6;
  const max = Math.max(1, ...years.map((y) => counts[y] ?? 0));
  const slot = width / years.length;
  const barWidth = slot * 0.6;

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label="iNaturalist spotted lanternfly sightings per year in Massachusetts" className="overflow-visible">
      <text x={width / 2} y={font} textAnchor="middle" className="fill-fg-muted font-mono uppercase" style={{ fontSize: font, letterSpacing: "0.12em" }}>
        {title}
      </text>
      <line x1={0} x2={width} y1={baseline + 0.5} y2={baseline + 0.5} stroke="var(--hairline-strong)" />
      {years.map((year, i) => {
        const total = counts[year] ?? 0;
        const value = year === activeYear ? Math.min(activeCount, total) : total;
        const full = Math.max(1.5, (total / max) * (baseline - top));
        const h = Math.max(1.5, (value / max) * (baseline - top));
        const x = i * slot + (slot - barWidth) / 2;
        return (
          <g key={year}>
            {year >= activeYear ? (
              <rect x={x} width={barWidth} y={baseline - full} height={full} rx={1.5} fill="none" stroke="var(--hairline-strong)" strokeDasharray="2 2" />
            ) : null}
            {year <= activeYear ? (
              <rect x={x} width={barWidth} y={baseline - h} height={h} rx={1.5} fill="var(--map-new)" />
            ) : null}
            {year === activeYear ? (
              <text x={x + barWidth / 2} y={baseline - full - 5} textAnchor="middle" className="fill-fg font-mono" style={{ fontSize: font }}>
                {format.format(value)}
              </text>
            ) : null}
            <text
              x={x + barWidth / 2}
              y={height - 2}
              textAnchor="middle"
              className={`font-mono ${year === activeYear ? "fill-fg" : "fill-fg-faint"}`}
              style={{ fontSize: font }}
            >
              {String(year).slice(2)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
