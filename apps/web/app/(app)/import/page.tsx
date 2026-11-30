import type { Metadata } from "next";
import { ImportWorkspace } from "@/components/import/ImportWorkspace";

export const metadata: Metadata = {
  title: "Import",
  description:
    "Drop a field session's photos: Understory groups them into plants, suggests a species and a calibrated decision for each, and maps the invasive ones once a steward has confirmed every plant.",
};

export default function ImportPage() {
  return <ImportWorkspace />;
}
