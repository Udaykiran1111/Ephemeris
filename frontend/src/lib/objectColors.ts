/**
 * Object-type colours: the ONE source for the globe (Globe.tsx), the landing hero (HeroGlobe.tsx) and the
 * Objects panel legend (ObjectsPanel.tsx). Owner decision 2026-11-26 (PLAN_AND_STATE § 7): payloads white,
 * debris coral, rocket bodies blue. tests/test_ui_object_colors.py fails if any consumer defines its own
 * values or these change without the test.
 *
 * Rules kept here so they travel with the values:
 * - Never the alert-severity palette (critical #e66767, high #ec835a in SidePanel.tsx). Debris coral #ff8fab is
 *   ΔE76 24 from critical and 37 from high; #ff8a80 was rejected at ΔE 12.
 * - Colour is never the only cue: every use pairs the colour with a word (OBJECT_TYPE_LABEL) in a legend,
 *   a row or a tooltip.
 * - White dots get a faint dark outline (WHITE_DOT_OUTLINE) so they stay visible over clouds and ice.
 * - Contrast on #000 (WCAG): white 21:1, #ff8fab 9.8:1, #6cb4ff 9.6:1.
 */
export const OBJECT_COLORS = {
  payload: "#ffffff",
  rocket_body: "#6cb4ff",
  debris: "#ff8fab",
  unknown: "#8a8f98",
} as const;

export type ObjectType = keyof typeof OBJECT_COLORS;

export const OBJECT_TYPE_LABEL: Record<ObjectType, string> = {
  payload: "Payload",
  rocket_body: "Rocket body",
  debris: "Debris",
  unknown: "Unknown type",
};

export const OBJECT_TYPE_PLURAL: Record<ObjectType, string> = {
  payload: "Payloads",
  rocket_body: "Rocket bodies",
  debris: "Debris",
  unknown: "Unknown type",
};

/** Faint dark ring around white (payload) dots: globe and hero draw it as a slightly larger dark copy
 *  behind the dot; the panel dot uses the CSS ring. */
export const WHITE_DOT_OUTLINE = {
  color: "#000000",
  opacity: 0.6,
  scale: 1.5,                                // ring size relative to the dot
  css: "0 0 0 1px rgba(0, 0, 0, 0.6)",
} as const;

export function objectColor(type: string | null | undefined): string {
  return OBJECT_COLORS[(type ?? "unknown") as ObjectType] ?? OBJECT_COLORS.unknown;
}
