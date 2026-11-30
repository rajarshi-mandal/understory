import type { Metadata } from "next";
import { CoordinateWorkspace } from "@/components/coordinate/CoordinateWorkspace";
import { readPropertySummaries } from "@/lib/data/read-lexington";

export const metadata: Metadata = {
  title: "Workdays",
  description:
    "The coordinator's console: the volunteer roster, workdays planned and published to each phone, and the follow-ups due this week.",
};

export default function WorkdaysPage() {
  return <CoordinateWorkspace summaries={readPropertySummaries()} />;
}
