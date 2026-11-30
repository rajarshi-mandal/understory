"use client";

import { SpeciesDot } from "@/components/ui/Species";
import type { LayerVisibility } from "./MissionMap";

const LAYERS: { key: keyof LayerVisibility; label: string; swatch: React.ReactNode }[] = [
  {
    key: "patches",
    label: "Surveyed in person",
    swatch: (
      <span className="flex items-center gap-[3px]">
        <SpeciesDot species="oriental_bittersweet" className="size-[7px]" />
        <SpeciesDot species="knotweed" className="size-[7px]" />
        <SpeciesDot species="burning_bush" className="size-[7px]" />
      </span>
    ),
  },
  {
    key: "forecast",
    label: "Forecast",
    swatch: <span className="h-2 w-5 rounded-full bg-[linear-gradient(90deg,#e0b000,#e8762b,#d7263d)]" />,
  },
  { key: "trails", label: "Trails", swatch: <span className="w-5 border-t-[1.5px] border-dashed border-fg-muted" /> },
  {
    key: "occurrences",
    label: "iNaturalist reports",
    swatch: <span className="size-4 rounded-full bg-[radial-gradient(circle,var(--color-burning-bush)_0%,transparent_68%)]" />,
  },
];

export function LayerToggles({
  value,
  onChange,
  className,
}: {
  value: LayerVisibility;
  onChange: (next: LayerVisibility) => void;
  className?: string;
}) {
  return (
    <fieldset className={`glass rounded-[1.25rem] p-3 ${className ?? ""}`}>
      <legend className="sr-only">Map layers</legend>
      <p className="eyebrow px-1 pb-1.5">Layers</p>
      {LAYERS.map(({ key, label, swatch }) => (
        <button
          key={key}
          type="button"
          role="switch"
          aria-checked={value[key]}
          onClick={() => onChange({ ...value, [key]: !value[key] })}
          className="flex w-full items-center gap-2.5 rounded-xl px-1 py-1.5 text-left text-[0.8rem] transition-colors hover:bg-fg/[0.05]"
        >
          <span className="grid w-6 place-items-center">{swatch}</span>
          <span className={value[key] ? "text-fg" : "text-fg-faint"}>{label}</span>
          <span
            aria-hidden="true"
            className={`ml-auto flex h-4 w-7 items-center rounded-full p-0.5 transition-colors duration-300 ${
              value[key] ? "bg-accent" : "bg-hairline-strong"
            }`}
          >
            <span
              className={`size-3 rounded-full bg-bg shadow transition-transform duration-300 ease-[var(--ease-out-quint)] ${
                value[key] ? "translate-x-3" : ""
              }`}
            />
          </span>
        </button>
      ))}
    </fieldset>
  );
}
