import type { Verdict } from "@/lib/decision";

const STYLES: Record<Verdict, { label: string; className: string }> = {
  pull: { label: "Pull", className: "bg-fg text-bg" },
  dont_pull: { label: "Don’t pull", className: "bg-safe text-white" },
  inspect: { label: "Inspect", className: "bg-inspect text-ink" },
  other_invasive: { label: "Other invasive", className: "bg-other-invasive text-white" },
};

export function DecisionBadge({ action, className }: { action: Verdict; className?: string }) {
  const { label, className: tone } = STYLES[action];
  return (
    <span
      className={`inline-flex h-6 items-center rounded-full px-2.5 font-mono text-[0.66rem] font-medium tracking-[0.1em] uppercase ${tone} ${className ?? ""}`}
    >
      {label}
    </span>
  );
}
