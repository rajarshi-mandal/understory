import type { Metadata } from "next";
import { PlanWorkspace } from "@/components/plan/PlanWorkspace";
import { readPropertySummaries } from "@/lib/data/read-lexington";

export const metadata: Metadata = {
  title: "Planner",
  description:
    "Choose the areas, the crew, and the hours; Understory splits the crew into small groups, picks the patches that prevent the most future spread, and routes each group along the trails.",
};

export default function PlannerPage() {
  return <PlanWorkspace summaries={readPropertySummaries()} />;
}
