import type { ExpressionSpecification } from "maplibre-gl";

export type Focus = { property: string } | { ids: readonly string[] } | null;

const UNFOCUSED_OPACITY = 0.28;

export function focusTest(focus: Focus): ExpressionSpecification | null {
  if (!focus) return null;
  return "property" in focus
    ? ["==", ["get", "property_id"], focus.property]
    : ["in", ["get", "id"], ["literal", [...focus.ids]]];
}

export function focusOpacity(test: ExpressionSpecification | null): ExpressionSpecification | number {
  return test ? ["case", test, 1, UNFOCUSED_OPACITY] : 1;
}
