import type { RemovalMethod } from "@/lib/contracts";

export const REMOVAL_METHOD: Record<RemovalMethod, { label: string; done: string }> = {
  cut: { label: "Cut the stems and pull the seedlings", done: "cut" },
  pull: { label: "Pull out the whole plant, roots and all", done: "pulled" },
  treat: { label: "Herbicide, applied by a licensed applicator", done: "treated" },
};
