import { isOtherInvasive, OTHER_INVASIVE_NOTE, type Verdict } from "@/lib/decision";
import type { Suggestion } from "@/lib/import/types";

export function suggestionVerdict(suggestion: Suggestion): Verdict | "uncalibrated" {
  const { decision } = suggestion;
  if (decision.action === "other_invasive") return "other_invasive";
  if (decision.action !== "pull" && isOtherInvasive(decision.label ?? suggestion.top[0]?.species)) {
    return "other_invasive";
  }
  return decision.action;
}

export function decisionNote(suggestion: Suggestion | null): string | null {
  if (!suggestion) return null;
  if (suggestionVerdict(suggestion) === "other_invasive") return OTHER_INVASIVE_NOTE;
  const { decision } = suggestion;
  if (decision.action === "uncalibrated") return "No calibrated thresholds yet: no PULL guarantee.";
  const n = suggestion.n_classified;
  if (decision.action === "pull") {
    return n > 1
      ? `All ${n} photos pass the PULL test (α = ${decision.alpha * 100}%).`
      : `Passes the PULL test (α = ${decision.alpha * 100}%).`;
  }
  if (decision.action === "inspect" && decision.reason === "retake") {
    const why = new Set((decision.retake?.why ?? []).flatMap((w) => w.split("+")));
    const taken = [why.has("zoom") ? "zoomed past 2×" : null, why.has("blur") ? "blurry" : null]
      .filter(Boolean)
      .join(" and ");
    return `Looks like a target, but the photo${n > 1 ? "s were" : " was"} ${taken || "outside the calibrated conditions"}: the guarantee doesn’t cover ${n > 1 ? "them" : "it"}. Retake closer at 1× or 2×.`;
  }
  if (decision.action === "inspect") {
    return decision.photos_passing > 0
      ? `${decision.photos_passing} of ${n} photos pass the PULL test: look closer before pulling.`
      : "The guarantee doesn’t hold: look closer before pulling.";
  }
  return "A native or look-alike is likely: leave it standing.";
}
