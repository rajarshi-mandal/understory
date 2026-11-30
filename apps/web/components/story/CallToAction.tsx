import Link from "next/link";
import { ArrowRight } from "@/components/ui/Arrow";

const BACKDROP = [
  "radial-gradient(110% 120% at 0% 0%, color-mix(in oklab, var(--color-moss) 62%, transparent) 0%, transparent 55%)",
  "radial-gradient(75% 95% at 100% 100%, color-mix(in oklab, var(--color-bittersweet) 20%, transparent) 0%, transparent 62%)",
  "radial-gradient(55% 60% at 92% 0%, color-mix(in oklab, #7cc7a0 10%, transparent) 0%, transparent 70%)",
  "linear-gradient(160deg, var(--color-canopy) 0%, var(--color-forest-night) 74%)",
].join(", ");

export function CallToAction() {
  return (
    <section aria-labelledby="cta-title" className="px-3 pb-24 sm:px-4 lg:pb-32">
      <div
        data-theme="dark"
        style={{ background: BACKDROP }}
        className="relative isolate mx-auto max-w-[90rem] overflow-hidden rounded-[2rem] px-6 py-20 text-fg ring-1 ring-hairline sm:px-12 lg:rounded-[2.5rem] lg:px-20 lg:py-28"
      >
        <h2
          id="cta-title"
          className="font-display max-w-[22ch] text-[clamp(2.6rem,7vw,6rem)] leading-[0.92] tracking-[-0.04em] text-balance"
        >
          Try it on <em>Turning Mill&nbsp;Pond.</em>
        </h2>
        <p className="mt-8 text-[1.1rem] leading-relaxed text-pretty text-fg-muted lg:text-[1.3rem]">
          The map shows Lexington’s conservation land in 3D: where the invasives are, where they’re heading, and the
          workday that prevents the most spread. Pick a crew and a morning to see the plan.
        </p>
        <div className="mt-12 flex flex-wrap gap-3">
          <Link
            href="/explore"
            className="group inline-flex h-13 items-center gap-2.5 rounded-full bg-paper px-6 text-[0.98rem] font-medium text-ink transition-transform duration-300 ease-[var(--ease-out-quint)] hover:scale-[1.02] active:scale-[0.98]"
          >
            Explore the woods
            <ArrowRight className="size-4 transition-transform duration-300 ease-[var(--ease-out-quint)] group-hover:translate-x-0.5" />
          </Link>
          <Link
            href="/planner?property=turning-mill-pond"
            className="inline-flex h-13 items-center rounded-full bg-white/[0.14] px-6 text-[0.98rem] font-medium text-fg transition-[background-color,scale] duration-300 ease-[var(--ease-out-quint)] hover:scale-[1.02] hover:bg-white/[0.2] active:scale-[0.98]"
          >
            Plan a workday
          </Link>
        </div>
      </div>
    </section>
  );
}
