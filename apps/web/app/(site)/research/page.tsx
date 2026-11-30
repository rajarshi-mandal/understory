import type { Metadata } from "next";
import Link from "next/link";
import habitatTown from "@/assets/figures/habitat/town-suitability.png";
import habitatPond from "@/assets/figures/habitat/turning-mill-pond.png";
import invasionMap from "@/assets/figures/invasion/forecast-2027-map.png";
import invasionCount from "@/assets/figures/invasion/new-towns-2026.png";
import simKernels from "@/assets/figures/sim/dispersal-kernels.png";
import { DataTable, Equation, Figure, GraphicFigure, Tex } from "@/components/research/Blocks";
import { DecisionPies } from "@/components/research/DecisionPies";
import { LeadTime } from "@/components/research/LeadTime";
import { readBakedForecast } from "@/lib/data/read-baked";
import { formatNumber } from "@/lib/format";
import { speciesInfo } from "@/lib/species";

export const metadata: Metadata = {
  title: "Research",
  description:
    "How Understory senses invasive species with a statistical guarantee, forecasts their spread, and plans volunteer work to prevent the most of it.",
};

function SectionHeader({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <h2 id={id} className="font-display scroll-mt-24 text-[clamp(2.1rem,5.4vw,3.3rem)] leading-[1.02] tracking-[-0.035em]">
      {children}
    </h2>
  );
}

function Subhead({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="font-display mt-16 border-t border-hairline pt-6 text-[1.6rem] leading-tight tracking-[-0.02em]">
      {children}
    </h3>
  );
}

function forecastSentence() {
  const forecast = readBakedForecast("turning-mill-pond");
  const last = forecast?.layers.at(-1);
  if (!forecast || !last) return null;
  const year = forecast.base_year + last.year;
  const [top] = forecast.patches.toSorted(
    (a, b) => (forecast.per_patch_seed_shadow_m2[b.id] ?? 0) - (forecast.per_patch_seed_shadow_m2[a.id] ?? 0),
  );
  const name = top ? speciesInfo(top.species).label.toLowerCase() : "";
  return (
    <>
      If nobody acts, Turning Mill Pond’s {forecast.patches.length} surveyed patches are expected to cover{" "}
      {formatNumber(last.expected_invaded_m2)} m² by {year}
      {top ? (
        <>
          , and clearing its most impactful patch ({/^[aeiou]/.test(name) ? "an" : "a"} {name}) this fall prevents{" "}
          {formatNumber(forecast.per_patch_seed_shadow_m2[top.id] ?? 0)} m² of that
        </>
      ) : null}
      .{" "}
    </>
  );
}

const SOURCES = [
  ["Spotted lanternfly town listings", "the Massachusetts Department of Agricultural Resources, Oct 2026"],
  ["Town boundaries, rail, and highways", "MassGIS, with population from the 2020 Census"],
  ["Sightings, plant records, and training photos", "iNaturalist, under CC0, CC BY, and CC BY-NC licenses"],
  ["Canopy and terrain", "USGS 3DEP lidar, 2021"],
  ["Land cover, wetlands, and water", "MassGIS Land Cover/Land Use 2016, MassDEP wetlands, and MassGIS hydrography"],
  ["Conservation land", "MassGIS Protected and Recreational OpenSpace and the Town of Lexington’s parcels"],
  ["Trails and buildings", "the Town of Lexington and OpenStreetMap contributors"],
  ["Elevation for the 3D maps", "Mapzen Terrain Tiles on AWS Open Data from USGS 3DEP"],
  ["Field observations", "Lexington steward patrols with geotagged photos"],
];

const prose = "text-[1.0625rem] leading-[1.75] text-fg-muted [&_strong]:font-medium [&_strong]:text-fg";
const link = "text-fg underline decoration-hairline-strong underline-offset-4 hover:decoration-fg";

export default function ResearchPage() {
  return (
    <main className="px-4 pt-32 pb-24 sm:px-6 lg:pt-40">
      <div className="@container mx-auto max-w-[46rem]">
        <h1
          style={{ fontVariationSettings: '"opsz" 144, "SOFT" 40, "WONK" 0' }}
          className="font-display text-[9.85cqi] leading-[0.92] tracking-[-0.045em] whitespace-nowrap"
        >
          The science <em style={{ fontVariationSettings: '"opsz" 144, "SOFT" 100, "WONK" 1' }}>under</em> Understory
        </h1>

        <div className="mt-20 space-y-28 lg:mt-24">
          <section aria-labelledby="sense">
            <SectionHeader id="sense">
              Identification
            </SectionHeader>
            <div className={`${prose} mt-8 space-y-5`}>
              <p>
                A native pulled by mistake is gone forever while a missed invasive can be removed next week. Understory
                gives one of four answers: <strong>PULL</strong> for a core invasive target,{" "}
                <strong>DON’T PULL</strong> for a native or look-alike, and <strong>OTHER INVASIVE</strong> for a
                secondary invasive like barberry. Otherwise, it says <strong>INSPECT</strong> and asks for the view
                that would settle it.
              </p>
              <p>
                A BioCLIP 2 foundation model (adapted with LoRA) is distilled into a much smaller ViT-B/16 that runs
                offline on an iPhone. Its PULL threshold <Tex>{String.raw`\tau`}</Tex> is set so that at most{" "}
                <Tex>{String.raw`\alpha`}</Tex> of natives and look-alikes are told to PULL with probability{" "}
                <Tex>{String.raw`1-\delta`}</Tex>.
              </p>
            </div>
            <div className="mt-8">
              <Equation tex={String.raw`\tau = \min\left\{\, s_{(k)} \;:\; F_{\operatorname{Beta}(n-k+1,\,k)}(\alpha) \ge 1-\delta \,\right\}`} />
            </div>
            <p className={`${prose} mt-8`}>
              Everything is tested on the geographic holdout of 16,987 Massachusetts photos by 3,940 people, none of
              whom appear in training.
            </p>
            <div className="mt-12">
              <GraphicFigure
                n={1}
                title="Decisions on the MA holdout."
                caption="How often the app gave each answer for 16,987 Massachusetts photos, grouped by the plant category."
              >
                <DecisionPies />
              </GraphicFigure>
            </div>

            <Subhead>My field testing</Subhead>
            <p className={`${prose} mt-6`}>
              People who see a model’s answer tend to agree with it, so I labeled 126 plants at my two official
              conservation properties without seeing the answers. Understory caught 21 of 22 invasives and told 1 of 82
              natives to PULL. This one was a raspberry shot at 4.7× zoom, so the camera now stops at 2× magnification.
            </p>
          </section>

          <section aria-labelledby="forecast">
            <SectionHeader id="forecast">
              Forecast
            </SectionHeader>

            <Subhead>Spreading on a grid</Subhead>
            <p className={`${prose} mt-6`}>
              Each surveyed patch spreads by a stage-structured, stochastic integrodifference model. Next year’s plants{" "}
              <Tex>{"n_{t+1}"}</Tex> at a point <Tex>x</Tex> add up what this year’s plants <Tex>{"f(n_t)"}</Tex> produce
              everywhere, carried by each species’ dispersal kernel <Tex>k</Tex>, and keep what the habitat{" "}
              <Tex>{"H(x)"}</Tex> lets settle. Every number comes from the literature.
            </p>
            <div className="mt-8">
              <Equation tex={String.raw`n_{t+1}(x) = H(x) \int k(x-y)\, f\big(n_t(y)\big)\, \mathrm{d}y`} />
            </div>
            <div className="mt-12">
              <Figure
                n={2}
                image={simKernels}
                alt="Curves of the share of seeds carried beyond each distance, on log axes: bittersweet and burning bush reach past a kilometer, tree of heaven a few hundred meters, knotweed a few meters."
                title="How far each species travels."
              >
                The graph shows the proportion of seeds and rhizome fragments that are carried farther than each
                specified distance. Birds take bittersweet and burning bush seeds hundreds of meters, while knotweed
                spreads only a few meters by rhizome.
              </Figure>
            </div>
            <p className={`${prose} mt-10`}>
              A Monte Carlo ensemble turns this into each 2 m cell’s chance of invasion, year by year. {forecastSentence()}
              The same C++ simulator runs in your browser as WebAssembly, so the impact of{" "}
              <Link href="/explore?patch=field-2026-10-15-p0041" className={link}>
                skipping a patch
              </Link>{" "}
              is simulated on your own computer.
            </p>

            <Subhead>Learned habitat</Subhead>
            <p className={`${prose} mt-6`}>
              Species distribution models (MaxEnt and boosted trees) learn where a seed can establish from{" "}
              <strong>22,271 iNaturalist plant records</strong> in and around Lexington, against 2 m maps of lidar,
              terrain, and land cover. Records of all plants, made by the same people on the same paths, serve as the
              background, so the models learn habitat as opposed to where people walk.
            </p>
            <div className="mt-10 space-y-14">
              <Figure
                n={3}
                image={habitatTown}
                alt="Four maps of Lexington in a grid, one per species, shaded by learned habitat suitability with iNaturalist presence sites as dots."
                title="Where each plant can grow."
              >
                Learned habitat suitability across Lexington and 1 km around it, from 0 (pale) to 1 (dark), with the
                iNaturalist sites each model learned from as dots. The inner outline is the town line.
              </Figure>
              <Figure
                n={4}
                image={habitatPond}
                alt="Eight maps of Turning Mill Pond in four rows, one per species: hand-rule suitability on the left, learned suitability on the right."
                title="Rules against learning."
              >
                Turning Mill Pond on a 2 m grid with the old hand-written rules (left) and the learned models (right)
                using the color scale from Figure 3. The black outline is the property while the thin lines are trails.
              </Figure>
            </div>

            <Subhead>Town by town</Subhead>
            <p className={`${prose} mt-6`}>
              A Bayesian discrete-time hazard model gives each of Massachusetts’ 351 towns a chance of its first spotted
              lanternfly listing next year from road/rail links to infested towns, population, host trees, and
              iNaturalist effort. After being fit only through 2025, it ranked the towns listed in 2026 with an AUC of
              0.90.
            </p>
            <div className="mt-10 space-y-14">
              <Figure
                n={5}
                image={invasionMap}
                alt="Massachusetts towns shaded by their chance of being listed in 2027; already-listed towns in black; the six likeliest towns labeled, Bedford among them."
                title="Spotted lanternfly listing likelihood."
              >
                Each unlisted town’s chance of a first listing in 2027; about 32 new towns are expected. In the 5th
                Congressional District outlined in green, Bedford (at 69%) is the only one of 23 cities and towns not yet
                listed.
              </Figure>
              <Figure
                n={6}
                image={invasionCount}
                alt="Histogram of the predicted number of towns newly listed in 2026, centered near 57, with a line at the 55 that were listed."
                title="How many towns?"
              >
                Made with data only through 2025, the forecast expected 57 new towns in 2026 while 55 were actually
                listed.
              </Figure>
              <GraphicFigure
                n={7}
                title="Did citizen scientists see it first?"
                caption="Each dot is one of the 165 towns listed from 2021 to 2026. iNaturalist users reported spotted lanternfly before the state did in 13 of them, by a median of one year."
              >
                <LeadTime />
              </GraphicFigure>
            </div>
          </section>

          <section aria-labelledby="control">
            <SectionHeader id="control">
              Allocating scarce hours
            </SectionHeader>
            <p className={`${prose} mt-8`}>
              A workday is a budget of volunteer minutes. Each patch is worth the spread that clearing it prevents over
              five years and costs the walk plus the work. <strong>Timefold Solver</strong> splits the crew into groups of
              two to five and routes each along the trails, solving a team orienteering problem with time windows. The
              plan is the set of patches <Tex>S</Tex> that prevents the most spread, where <Tex>{"A_5(S)"}</Tex> is the
              area invaded in year 5 if <Tex>S</Tex> is cleared now and <Tex>{String.raw`\mathcal{R}(B)`}</Tex> has
              every set the crew can clear within its minutes <Tex>B</Tex>.
            </p>
            <div className="mt-8">
              <Equation
                tex={String.raw`\max_{S \in \mathcal{R}(B)} F(S), \qquad F(S) = \mathbb{E}\big[A_5(\varnothing) - A_5(S)\big]`}
              />
            </div>
            <p className={`${prose} mt-8`}>
              For speed, the planner adds up single-patch values <Tex>{String.raw`F(\{p\})`}</Tex>, then simulates the
              chosen patches together so overlapping spread isn’t counted twice. In simulated workdays, it prevents 12%
              more spread than clearing the largest patches first. On the 25 real patches from my field testing, every
              crew that follows the plan prevents more spread than the same crew clearing patches in the order the trail
              passes them.
            </p>
            <div className="mt-8">
              <DataTable
                columns={["Crew", "Planned (m²)", "Trail order (m²)", "Gain"]}
                rows={[
                  ["Turning Mill Pond, 3 volunteers × 2 h", "28,558", "19,277", "+48.1%"],
                  ["Turning Mill Pond, 5 volunteers × 3 h", "41,571", "30,067", "+38.3%"],
                  ["Turning Mill Pond, 8 volunteers × 3 h", "54,006", "46,591", "+15.9%"],
                  ["Wright Farm, 3 volunteers × 2 h", "16,554", "9,675", "+71.1%"],
                  ["Wright Farm, 5 volunteers × 3 h", "30,774", "21,891", "+40.6%"],
                  ["Wright Farm, 8 volunteers × 3 h", "39,310", "31,130", "+26.3%"],
                ]}
                highlight={0}
                caption="Spread prevented by year 5, mean of 400 paired simulations. Patch sizes were not recorded, so every patch is a 25 m² disc here."
              />
            </div>
            <p className={`${prose} mt-10`}>
              Try it now by{" "}
              <Link href="/planner" className={link}>
                planning a workday
              </Link>{" "}
              for a sample crew or explore every invasive patch on{" "}
              <Link href="/explore" className={link}>
                the map
              </Link>
              .
            </p>
          </section>

          <section aria-labelledby="data">
            <SectionHeader id="data">Sources and reproducibility</SectionHeader>
            <ul className="mt-8 list-disc space-y-3 pl-5 text-[1rem] leading-relaxed text-fg-muted marker:text-fg-faint">
              {SOURCES.map(([what, from]) => (
                <li key={what} className="pl-1">
                  <span className="text-fg">{what}</span> from {from}
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </main>
  );
}
