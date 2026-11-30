import type { PatchStatus } from "@/lib/contracts";
import { speciesInfo, speciesShape, type SpeciesShape } from "@/lib/species";

const SHAPE_PATHS: Record<SpeciesShape, string> = {
  circle: "M5 0A5 5 0 1 1-5 0A5 5 0 1 1 5 0Z",
  triangle: "M0-5.8L5.4 3.6H-5.4Z",
  diamond: "M0-5.8L5.8 0L0 5.8L-5.8 0Z",
  square: "M-4.4-4.4H4.4V4.4H-4.4Z",
  hexagon: "M0-5.4L4.7-2.7V2.7L0 5.4L-4.7 2.7V-2.7Z",
};

export function SpeciesDot({ species, className }: { species: string; className?: string }) {
  const { color, accent } = speciesInfo(species);
  return (
    <svg aria-hidden="true" viewBox="-6.5 -6.5 13 13" className={`inline-block size-2.5 shrink-0 overflow-visible ${className ?? ""}`}>
      <path d={SHAPE_PATHS[speciesShape(species)]} fill={color} stroke={accent ?? "none"} strokeWidth={accent ? 1.5 : 0} />
    </svg>
  );
}

export const STATUS_META: Record<PatchStatus, { label: string; color: string }> = {
  active: { label: "Active", color: "#e8762b" },
  monitoring: { label: "Monitoring", color: "#e0b000" },
  treated: { label: "Treated", color: "#7aa7d9" },
  cleared: { label: "Cleared", color: "#3fa37a" },
};

export const STATUS_ORDER: PatchStatus[] = ["active", "monitoring", "treated", "cleared"];

export function StatusPill({ status }: { status: PatchStatus }) {
  return (
    <span className="inline-flex items-center rounded-full border border-hairline px-2 py-0.5 text-[0.7rem] text-fg-muted">
      {STATUS_META[status].label}
    </span>
  );
}
