import type { Alert } from "../api";

/**
 * Alert pill wording (UI Batch 3). Ephemeris never shows a collision probability: public element sets carry
 * no covariance. A screening alert says only that the sampled miss distance fell inside the screening radius.
 */
export const SCREENING_RULES = new Set(["conjunction_risk", "co_orbital_proximity"]);

export const INSIDE_SCREENING_RADIUS = "inside screening radius";

/** Pill text for an alert, or null for rules that are not distance screens. */
export function screeningPill(a: Pick<Alert, "rule" | "threshold_value">): string | null {
  if (!SCREENING_RULES.has(a.rule)) return null;
  return a.threshold_value != null
    ? `${INSIDE_SCREENING_RADIUS} (${a.threshold_value.toLocaleString(undefined, { maximumFractionDigits: 2 })} km)`
    : INSIDE_SCREENING_RADIUS;
}
