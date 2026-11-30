import { InView } from "@/components/ui/InView";
import { ForecastVisual, PlanVisual, SenseVisual } from "./LoopVisuals";

const STAGES = [
  {
    name: "Identify",
    title: "What is this plant?",
    body: "Any web search can name a plant, but Understory tells a volunteer whether to pull it and how. It says Pull only when conformal risk control keeps the rate of mistakenly pulled natives below α. When unsure, it asks for a specific photo, like a closeup of where fruit sits, to tell apart Oriental and American bittersweet.",
    Visual: SenseVisual,
  },
  {
    name: "Forecast",
    title: "Where will it spread?",
    body: "Understory’s simulator, developed from 42 published studies and lidar habitat maps, shows where every patch will be through five years. A Bayesian model that counteracts reporting bias forecasts which towns lanternflies reach next.",
    Visual: ForecastVisual,
  },
  {
    name: "Plan",
    title: "Where should the crew work?",
    body: "Based on the workday’s timeslot and the volunteers licensed to apply herbicide, Understory splits the crew into groups of two to five and routes them along the trails to prevent the most spread.",
    Visual: PlanVisual,
  },
];

export function Loop() {
  return (
    <section aria-labelledby="loop-title" className="border-t border-hairline">
      <div className="mx-auto max-w-[90rem] px-4 pt-20 pb-28 sm:px-6 lg:px-10 lg:pt-28 lg:pb-36">
        <h2 id="loop-title" className="sr-only">
          How it works
        </h2>
        <p className="text-[clamp(1.2rem,2vw,1.6rem)] leading-relaxed">
          Public health interventions fight outbreaks with surveillance and forecasting. Understory does the same for
          the woods. Before every workday, it focuses on these questions, so a Saturday morning of volunteer work
          prevents the most harm.
        </p>

        <ol className="mt-16 grid gap-6 md:grid-cols-3 md:gap-5 lg:gap-8">
          {STAGES.map(({ name, title, body, Visual }) => (
            <li key={name}>
              <InView className="flex h-full flex-col">
                <Visual />
                <h3 className="font-display mt-6 border-t border-hairline pt-5 text-[1.75rem] leading-[1.08] tracking-[-0.02em]">{title}</h3>
                <p className="mt-3 text-[0.975rem] leading-relaxed text-fg-muted">{body}</p>
              </InView>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
