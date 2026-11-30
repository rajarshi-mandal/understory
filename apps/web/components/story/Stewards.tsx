import Image from "next/image";
import { InView, InViewCounter } from "@/components/ui/InView";
import { readVolunteerPhotos, type VolunteerPhoto } from "@/lib/data/volunteer-photos";
import bittersweet from "@/public/photos/field/bittersweet.jpg";

const STATS = [
  { value: 230, prefix: "", suffix: "+", label: "volunteer stewards" },
  { value: 26, prefix: "", suffix: "", label: "conservation areas" },
  { value: 1400, prefix: "", suffix: "", label: "acres of protected woods, meadows, and wetlands" },
];

const FRAME = "relative overflow-hidden rounded-[1.75rem] shadow-[0_40px_80px_-40px_rgb(var(--shadow-rgb)/0.6)]";

export function Stewards() {
  const volunteers = readVolunteerPhotos();
  return (
    <section aria-labelledby="stewards-title" className="mx-auto max-w-[90rem] px-4 pt-28 pb-20 sm:px-6 lg:px-10 lg:pt-40 lg:pb-28">
      <div className="grid gap-14 lg:grid-cols-12 lg:gap-10">
        <div className="lg:col-span-6">
          <h2
            id="stewards-title"
            className="font-display text-[clamp(2.4rem,5.6vw,5rem)] leading-[0.95] tracking-[-0.035em] text-balance"
          >
            Looking after the <em>woods</em>
          </h2>
          <p className="mt-8 max-w-[34rem] text-[1.15rem] leading-relaxed">
            Lexington’s conservation land is cared for by volunteers. They know almost every trail intimately but have
            limited time.
          </p>
          <p className="mt-5 max-w-[34rem] text-[1.025rem] leading-relaxed text-fg-muted">
            Every workday is a triage decision. Which patch first? Pulling the wrong vine kills a native, while skipping
            the right one intensifies next year’s problem. Understory turns that judgment call into a plan everyone can
            trust.
          </p>

          <dl className="mt-14 grid grid-cols-3 border-t border-hairline">
            {STATS.map(({ value, prefix, suffix, label }) => (
              <div key={label} className="border-r border-hairline px-3 pt-6 text-center last:border-r-0">
                <dt className="sr-only">{label}</dt>
                <dd className="font-mono tabular text-[clamp(1.7rem,4.2vw,3.4rem)] leading-none tracking-[-0.05em]">
                  {prefix ? <span className="text-fg-faint">{prefix}</span> : null}
                  <InViewCounter value={value} />
                  {suffix}
                </dd>
                <dd className="mx-auto mt-3 max-w-[12rem] text-[0.8rem] leading-snug text-balance text-fg-muted">{label}</dd>
              </div>
            ))}
          </dl>
        </div>

        <figure className="lg:col-span-5 lg:col-start-8">
          {volunteers.photos.length ? (
            <InView>
              <Volunteers photos={volunteers.photos.slice(0, 3)} />
            </InView>
          ) : (
            <div className={FRAME}>
              <Image
                src={bittersweet}
                alt="Oriental bittersweet vines blanketing the ground and climbing a tree at the edge of Turning Mill Pond"
                sizes="(min-width: 1024px) 36vw, 100vw"
                placeholder="blur"
                className="aspect-[4/5] w-full object-cover"
              />
              <div className="glass absolute bottom-4 left-4 flex items-center gap-2.5 rounded-full py-1.5 pr-3.5 pl-2">
                <span className="size-2.5 rounded-full bg-bittersweet shadow-[0_0_0_4px_rgb(232_118_43/0.25)]" />
                <span className="text-[0.8rem] font-medium">Oriental bittersweet</span>
                <span className="font-mono text-[0.7rem] text-fg-muted">PULL</span>
              </div>
            </div>
          )}
          <figcaption className="eyebrow mt-4 flex flex-wrap gap-x-10 gap-y-1 leading-relaxed normal-case tracking-[0.04em]">
            {captionParts(volunteers.photos.length ? volunteers.caption : ["Turning Mill Pond, Lexington", "Photo: Rajarshi Mandal"]).map(
              (part) => (
                <span key={part}>{part}</span>
              ),
            )}
          </figcaption>
        </figure>
      </div>
    </section>
  );
}

const captionParts = (caption: string | string[] | null) => (caption === null ? [] : typeof caption === "string" ? [caption] : caption);

function Volunteers({ photos }: { photos: VolunteerPhoto[] }) {
  if (photos.length === 1) {
    return (
      <div className={FRAME}>
        <Photo photo={photos[0]} sizes="(min-width: 1024px) 36vw, 100vw" className="aspect-[4/5]" />
      </div>
    );
  }
  if (photos.length === 2) {
    return (
      <div className="grid grid-cols-2 gap-3">
        {photos.map((photo) => (
          <div key={photo.src} className={FRAME}>
            <Photo photo={photo} sizes="(min-width: 1024px) 18vw, 50vw" className="aspect-[3/4]" />
          </div>
        ))}
      </div>
    );
  }
  const [tall, ...stacked] = photos;
  return (
    <div className="grid grid-cols-[1.3fr_1fr] gap-3">
      <div className={`${FRAME} row-span-2`}>
        <Photo photo={tall} sizes="(min-width: 1024px) 21vw, 56vw" className="absolute inset-0 h-full" />
      </div>
      {stacked.map((photo) => (
        <div key={photo.src} className={FRAME}>
          <Photo photo={photo} sizes="(min-width: 1024px) 16vw, 44vw" className="aspect-[4/5]" />
        </div>
      ))}
    </div>
  );
}

function Photo({ photo, sizes, className }: { photo: VolunteerPhoto; sizes: string; className: string }) {
  return (
    <>
      <Image src={photo.src} alt={photo.alt} width={photo.width} height={photo.height} sizes={sizes} className={`w-full object-cover object-top ${className}`} />
      {photo.marks?.length ? (
        <svg
          viewBox={`0 0 ${photo.width} ${photo.height}`}
          preserveAspectRatio="xMidYMin slice"
          className="pointer-events-none absolute inset-0 size-full drop-shadow-[0_1px_2px_rgb(0_0_0/0.5)]"
          aria-hidden="true"
        >
          {photo.marks.map((mark, i) => (
            <path
              key={mark.join()}
              d={loopPath(mark, photo.width, photo.height, i)}
              pathLength={1}
              fill="none"
              stroke="#fff"
              strokeWidth={photo.width * 0.01}
              strokeLinecap="round"
              strokeDasharray="1"
              strokeDashoffset="1"
              style={{ animationDelay: `${400 + i * 500}ms` }}
              className="group-data-[inview=true]:animate-[draw_1.4s_var(--ease-in-out-quint)_forwards]"
            />
          ))}
        </svg>
      ) : null}
      {photo.label ? (
        <span className="glass absolute bottom-2.5 left-2.5 rounded-full px-3 py-1 text-[0.72rem] font-medium">{photo.label}</span>
      ) : null}
    </>
  );
}

function loopPath([cx, cy, rx, ry]: [number, number, number, number], width: number, height: number, seed: number) {
  const steps = 24;
  const start = -2.5 + seed * 0.9;
  const points = Array.from({ length: steps + 1 }, (_, i) => {
    const t = i / steps;
    const angle = start + t * Math.PI * 2.16;
    const k = 1 + 0.045 * Math.sin(3 * angle + seed * 2) + 0.07 * t;
    return [cx * width + rx * width * k * Math.cos(angle), cy * height + ry * height * k * Math.sin(angle)] as const;
  });
  const f = (n: number) => n.toFixed(1);
  let d = `M${f(points[0][0])} ${f(points[0][1])}`;
  for (let i = 0; i < steps; i++) {
    const [p0, p1, p2, p3] = [points[Math.max(0, i - 1)], points[i], points[i + 1], points[Math.min(steps, i + 2)]];
    d += `C${f(p1[0] + (p2[0] - p0[0]) / 6)} ${f(p1[1] + (p2[1] - p0[1]) / 6)} ${f(p2[0] - (p3[0] - p1[0]) / 6)} ${f(p2[1] - (p3[1] - p1[1]) / 6)} ${f(p2[0])} ${f(p2[1])}`;
  }
  return d;
}
