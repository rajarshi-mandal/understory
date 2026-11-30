import type { Metadata } from "next";
import { MissionControl } from "@/components/mission/MissionControl";
import { readPropertySummaries } from "@/lib/data/read-lexington";

export const metadata: Metadata = {
  title: "Explore",
  description:
    "Lexington's conservation land in 3D: every invasive patch, its five-year spread forecast, and the decisions behind it.",
};

export default function ExplorePage() {
  return <MissionControl summaries={readPropertySummaries()} />;
}
