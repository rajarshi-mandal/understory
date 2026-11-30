import type { DecisionAction } from "@/lib/contracts";
import { SPECIES_KEYS, speciesInfo } from "@/lib/species";

export type Verdict = DecisionAction | "other_invasive";

export const OTHER_INVASIVE_NOTE =
  "Another invasive, not one of Understory’s four targets. Map it; remove it only if your workday covers it.";

const KNOWN = new Set<string>(SPECIES_KEYS);

export function isOtherInvasive(species: string | null | undefined): boolean {
  return species != null && KNOWN.has(species) && speciesInfo(species).group === "invasive_other";
}

export function verdictOf(decision: { action: DecisionAction; label: string }): Verdict {
  return decision.action !== "pull" && isOtherInvasive(decision.label) ? "other_invasive" : decision.action;
}
