"use client";

import { useId } from "react";
import { setTheme, useTheme } from "@/lib/theme/use-theme";

export function ThemeToggle({ className }: { className?: string }) {
  const theme = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  const maskId = useId();

  return (
    <button
      type="button"
      onClick={() => setTheme(next)}
      aria-label={next === "dark" ? "Switch to forest-night theme" : "Switch to paper theme"}
      title={next === "dark" ? "Forest night" : "Paper"}
      className={`group grid size-9 place-items-center rounded-full text-fg transition-colors duration-300 hover:bg-fg/[0.07] ${className ?? ""}`}
    >
      <svg viewBox="0 0 24 24" className="size-[18px] overflow-visible" aria-hidden="true">
        <mask id={maskId}>
          <rect x="-4" y="-4" width="32" height="32" fill="white" />
          <circle
            cx="16"
            cy="8"
            r="4.6"
            fill="black"
            className="translate-x-[9px] -translate-y-[9px] transition-transform duration-500 ease-[var(--ease-out-quint)] dark:translate-x-0 dark:translate-y-0"
          />
        </mask>
        <circle
          cx="12"
          cy="12"
          r="5"
          fill="currentColor"
          mask={`url(#${maskId})`}
          style={{ transformBox: "fill-box", transformOrigin: "center" }}
          className="transition-transform duration-500 ease-[var(--ease-out-quint)] dark:scale-[1.55]"
        />
        <g
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          style={{ transformBox: "view-box", transformOrigin: "center" }}
          className="transition-[transform,opacity] duration-500 ease-[var(--ease-out-quint)] dark:scale-50 dark:rotate-45 dark:opacity-0"
        >
          <path d="M12 1.8v2.4M12 19.8v2.4M1.8 12h2.4M19.8 12h2.4M4.8 4.8l1.7 1.7M17.5 17.5l1.7 1.7M4.8 19.2l1.7-1.7M17.5 6.5l1.7-1.7" />
        </g>
      </svg>
    </button>
  );
}
