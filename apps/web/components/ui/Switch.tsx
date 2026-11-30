"use client";

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (checked: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative h-7 w-12 shrink-0 rounded-full border transition-colors duration-300 ${
        checked ? "border-transparent bg-lanternfly" : "border-hairline-strong bg-fg/[0.06]"
      }`}
    >
      <span
        aria-hidden="true"
        className={`absolute top-1/2 left-0.5 size-[1.375rem] -translate-y-1/2 rounded-full bg-bg-raised shadow-[0_1px_4px_rgb(var(--shadow-rgb)/0.3)] transition-transform duration-300 ease-[var(--ease-out-quint)] ${
          checked ? "translate-x-5" : ""
        }`}
      />
    </button>
  );
}
