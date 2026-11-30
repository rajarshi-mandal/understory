import Image from "next/image";
import Link from "next/link";
import { ArrowRight } from "@/components/ui/Arrow";

const FIELD_PHOTOS = [
  { file: "imp-20261017-5e1b4e-p0030.jpg", species: "Oriental bittersweet", place: "Wright Farm" },
  { file: "imp-20261017-01ba79-p0001.jpg", species: "Burning bush", place: "Turning Mill Pond" },
  { file: "imp-20261017-01ba79-p0017.jpg", species: "Knotweed", place: "Turning Mill Pond" },
  { file: "imp-20261017-5e1b4e-p0018.jpg", species: "Oriental bittersweet", place: "Wright Farm" },
  { file: "imp-20261017-5e1b4e-p0089.jpg", species: "Burning bush", place: "Wright Farm" },
  { file: "imp-20261017-5e1b4e-p0009.jpg", species: "Oriental bittersweet", place: "Wright Farm" },
  { file: "imp-20261017-01ba79-p0016.jpg", species: "Knotweed", place: "Turning Mill Pond" },
  { file: "imp-20261017-01ba79-p0045.jpg", species: "Burning bush", place: "Turning Mill Pond" },
];

export function Hero() {
  return (
    <section className="relative overflow-hidden pb-16 lg:pb-24">
      <div className="mt-[5.5rem] [mask-image:linear-gradient(to_right,transparent,black_5%,black_95%,transparent)]">
        <ul className="flex w-max animate-[marquee_70s_linear_infinite] gap-3 pr-3 hover:[animation-play-state:paused] motion-reduce:animate-none">
          {[0, 1].flatMap((copy) =>
            FIELD_PHOTOS.map((photo) => (
              <li
                key={`${copy}-${photo.file}`}
                aria-hidden={copy === 1 || undefined}
                className="relative aspect-[3/4] h-[clamp(11rem,30svh,17rem)] shrink-0 overflow-hidden rounded-2xl lg:[@media(max-height:700px)]:h-[clamp(8rem,24svh,17rem)]"
              >
                <Image
                  src={`/data/baked/photos/${photo.file}`}
                  alt={copy ? "" : `${photo.species} at ${photo.place}`}
                  fill
                  sizes="220px"
                  className="object-cover"
                />
                <p className="glass absolute right-2 bottom-2 left-2 truncate rounded-full px-3 py-1.5 text-center text-[0.72rem] font-medium">
                  {photo.species}
                </p>
              </li>
            )),
          )}
        </ul>
      </div>

      <div className="mx-auto w-full max-w-[90rem] px-4 sm:px-6 lg:px-10">
        <div className="mt-4 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
          <p className="eyebrow normal-case tracking-[0.04em]">Turning Mill Pond &amp; Wright Farm</p>
          <p className="font-mono text-[0.66rem] text-fg-faint">Photos taken by Rajarshi Mandal</p>
        </div>

        <div className="mt-12 w-fit max-w-full lg:mt-16 lg:[@media(max-height:800px)]:mt-10">
          <h1 className="font-display animate-[rise_1100ms_var(--ease-out-quint)_80ms_both] text-[clamp(2.7rem,8.6vw,10rem)] leading-[0.92] tracking-[-0.045em] text-balance">
            Invasions are <em className="text-lanternfly">epidemics.</em>
          </h1>
          <p className="mt-8 animate-[rise_1100ms_var(--ease-out-quint)_300ms_both] lg:[@media(max-height:800px)]:mt-6 text-[1.1rem] leading-relaxed text-pretty text-fg/80 [contain:inline-size] sm:text-[1.3rem] lg:text-[1.45rem]">
            Understory helps Lexington’s volunteer stewards decide where their hours go. It identifies invasive plants
            from a photo and says when it isn’t sure, simulates how each patch will spread, and plans the workday that
            prevents the most of it.
          </p>
        </div>
        <div className="mt-9 flex animate-[rise_1100ms_var(--ease-out-quint)_440ms_both] flex-wrap items-center gap-2 sm:gap-3 lg:[@media(max-height:800px)]:mt-7">
          <Link
            href="/explore"
            className="group inline-flex h-12 items-center gap-2.5 rounded-full bg-fg px-[1.125rem] text-[0.875rem] font-medium text-bg transition-transform duration-300 ease-[var(--ease-out-quint)] hover:scale-[1.02] active:scale-[0.98] sm:px-6 sm:text-[0.95rem]"
          >
            Explore the woods
            <ArrowRight className="size-4 transition-transform duration-300 ease-[var(--ease-out-quint)] group-hover:translate-x-0.5" />
          </Link>
          <Link
            href="/planner?property=turning-mill-pond"
            className="inline-flex h-12 items-center rounded-full border border-hairline-strong px-[1.125rem] text-[0.875rem] font-medium transition-transform duration-300 ease-[var(--ease-out-quint)] hover:scale-[1.02] active:scale-[0.98] sm:px-6 sm:text-[0.95rem]"
          >
            Plan a workday
          </Link>
        </div>
      </div>
    </section>
  );
}
