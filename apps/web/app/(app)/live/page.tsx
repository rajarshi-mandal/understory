import type { Metadata } from "next";
import { LiveWorkspace } from "@/components/live/LiveWorkspace";

export const metadata: Metadata = {
  title: "Live workday",
  description: "The workday leader's bird's-eye view: the crew on the trails, tasks turning green, and their messages.",
};

export default function LivePage() {
  return <LiveWorkspace />;
}
