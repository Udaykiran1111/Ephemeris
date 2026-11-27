import type { CatalogCounts, CatalogFilterTier, LivePosition } from "../api";
import type { ObjectType } from "./objectColors";

/**
 * Global-tab filter chips (UI Batch 2). Every count comes from GET /catalog/counts and uses its definitions:
 *   All           = tier in_orbit (catalogued objects with no SATCAT decay date)
 *   Active        = tier active (operational payloads)
 *   Debris        = tier in_orbit, by_type.debris
 *   Rocket bodies = tier in_orbit, by_type.rocket_body
 *   Constellations: /catalog/counts has no constellation definition yet, so the chip is shown disabled
 *                   with no count (never an invented number).
 * The globe view for a chip is the chip's tier, filtered by object type where the chip names one.
 */
export type ChipId = "all" | "active" | "debris" | "rocket_body" | "constellations";

export type Chip = {
  id: ChipId;
  label: string;
  tier: CatalogFilterTier;
  objectType: ObjectType | null;
  colourType: ObjectType | null;     // dot colour from lib/objectColors.ts (null: no single type)
  definitionKey: string | null;      // key in /catalog/counts definitions
  available: boolean;
};

export const CHIPS: Chip[] = [
  { id: "all", label: "All", tier: "in_orbit", objectType: null, colourType: null, definitionKey: "in_orbit", available: true },
  { id: "active", label: "Active", tier: "active", objectType: null, colourType: "payload", definitionKey: "active", available: true },
  { id: "debris", label: "Debris", tier: "in_orbit", objectType: "debris", colourType: "debris", definitionKey: "in_orbit", available: true },
  { id: "rocket_body", label: "Rocket bodies", tier: "in_orbit", objectType: "rocket_body", colourType: "rocket_body", definitionKey: "in_orbit", available: true },
  { id: "constellations", label: "Constellations", tier: "in_orbit", objectType: null, colourType: null, definitionKey: null, available: false },
];

export const CONSTELLATIONS_UNAVAILABLE =
  "Not defined in /catalog/counts yet, so there is no count or filter for it.";

export function chipCount(chip: Chip, counts: CatalogCounts | null): number | null {
  if (!counts || !chip.available) return null;
  const tier = counts.tiers[chip.tier];
  if (!tier) return null;
  return chip.objectType ? tier.by_type[chip.objectType] ?? 0 : tier.total;
}

export function chipTitle(chip: Chip, counts: CatalogCounts | null): string {
  if (!chip.available) return CONSTELLATIONS_UNAVAILABLE;
  const def = chip.definitionKey && counts?.definitions?.[chip.definitionKey];
  const scope = chip.objectType ? `${chip.label} within: ` : "";
  return def ? `${scope}${def}` : chip.label;
}

export function applyChip(positions: LivePosition[], chip: Chip): LivePosition[] {
  return chip.objectType ? positions.filter((p) => p.object_type === chip.objectType) : positions;
}

/** Freshness chips: same definitions as /catalog/counts (current = newest usable element set at most
 *  current_element_max_age_days old). Counts are for the chip's tier. */
export function freshnessCounts(chip: Chip, counts: CatalogCounts | null) {
  if (!counts || !chip.available) return null;
  const tier = counts.tiers[chip.tier];
  return {
    maxAgeDays: counts.current_element_max_age_days,
    fresh: tier.with_current_elements,
    staleOrNone: tier.with_stale_elements + tier.without_elements,
    stale: tier.with_stale_elements,
    none: tier.without_elements,
  };
}

/** Age of an element-set epoch in days, or null when unknown. */
export function epochAgeDays(epoch: string | null | undefined, nowMs = Date.now()): number | null {
  if (!epoch) return null;
  const t = Date.parse(epoch.includes("T") || epoch.includes("Z") ? epoch : epoch.replace(" ", "T"));
  return Number.isFinite(t) ? (nowMs - t) / 86_400_000 : null;
}

export function ageText(days: number | null): string {
  if (days == null) return "not available";
  if (days < 0) return "in the future (check the source)";
  if (days < 1) return `${Math.max(1, Math.round(days * 24))} h old`;
  return `${days.toFixed(1)} days old`;
}
