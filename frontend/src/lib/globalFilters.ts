import type { CatalogCounts, CatalogFilterTier, LivePosition } from "../api";
import type { ObjectType } from "./objectColors";

/**
 * Global-tab filter chips (UI Batch 2). Every count comes from GET /catalog/counts and uses its definitions:
 *   All           = tier in_orbit (catalogued objects with no SATCAT decay date)
 *   Active        = tier active (operational payloads)
 *   Debris        = tier in_orbit, by_type.debris
 *   Rocket bodies = tier in_orbit, by_type.rocket_body
 *   Constellations = tier constellations (in-orbit payloads named after a constellation; the prefixes and the
 *                    definition come from /catalog/counts); the globe asks the server for group=constellations.
 * The globe view for a chip is the chip's tier, filtered by object type or group where the chip names one.
 * Freshness chips (Fresh / Stale-none) filter the globe on each position's element_epoch with the same
 * threshold as /catalog/counts (current_element_max_age_days).
 */
export type ChipId = "all" | "active" | "debris" | "rocket_body" | "constellations";

export type CountTier = "all" | "in_orbit" | "active" | "constellations";

export type Chip = {
  id: ChipId;
  label: string;
  tier: CatalogFilterTier;           // positions tier fetched for the globe
  countTier: CountTier;              // /catalog/counts tier for the chip's count and freshness
  group: "constellations" | null;    // server-side group filter on /positions/bulk
  objectType: ObjectType | null;
  colourType: ObjectType | null;     // dot colour from lib/objectColors.ts (null: no single type)
  definitionKey: string | null;      // key in /catalog/counts definitions
  available: boolean;
};

export const CHIPS: Chip[] = [
  { id: "all", label: "All", tier: "in_orbit", countTier: "in_orbit", group: null, objectType: null, colourType: null, definitionKey: "in_orbit", available: true },
  { id: "active", label: "Active", tier: "active", countTier: "active", group: null, objectType: null, colourType: "payload", definitionKey: "active", available: true },
  { id: "debris", label: "Debris", tier: "in_orbit", countTier: "in_orbit", group: null, objectType: "debris", colourType: "debris", definitionKey: "in_orbit", available: true },
  { id: "rocket_body", label: "Rocket bodies", tier: "in_orbit", countTier: "in_orbit", group: null, objectType: "rocket_body", colourType: "rocket_body", definitionKey: "in_orbit", available: true },
  { id: "constellations", label: "Constellations", tier: "in_orbit", countTier: "constellations", group: "constellations", objectType: null, colourType: "payload", definitionKey: "constellations", available: true },
];

/** Shown only if the server predates the constellations tier (no count is ever invented). */
export const CONSTELLATIONS_UNAVAILABLE = "This server's /catalog/counts has no constellations tier.";

export function chipAvailable(chip: Chip, counts: CatalogCounts | null): boolean {
  return chip.available && (!counts || !!counts.tiers[chip.countTier]);
}

export function chipCount(chip: Chip, counts: CatalogCounts | null): number | null {
  if (!counts || !chipAvailable(chip, counts)) return null;
  const tier = counts.tiers[chip.countTier];
  if (!tier) return null;
  return chip.objectType ? tier.by_type[chip.objectType] ?? 0 : tier.total;
}

export function chipTitle(chip: Chip, counts: CatalogCounts | null): string {
  if (!chipAvailable(chip, counts)) return CONSTELLATIONS_UNAVAILABLE;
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
  if (!counts || !chipAvailable(chip, counts)) return null;
  const tier = counts.tiers[chip.countTier];
  if (!tier) return null;
  return {
    maxAgeDays: counts.current_element_max_age_days,
    fresh: tier.with_current_elements,
    staleOrNone: tier.with_stale_elements + tier.without_elements,
    stale: tier.with_stale_elements,
    none: tier.without_elements,
  };
}

export type FreshnessFilter = "any" | "fresh" | "stale";

/** Freshness of one plotted object: element_epoch at most maxAgeDays old = "fresh", older = "stale", no epoch in
 *  the response = "unknown" (shown only under "any"; never guessed). A plotted object always has an element set,
 *  so "none" never occurs on the globe. */
export function positionFreshness(p: LivePosition, maxAgeDays: number, nowMs = Date.now()): "fresh" | "stale" | "unknown" {
  const age = epochAgeDays(p.element_epoch ?? null, nowMs);
  if (age == null) return "unknown";
  return age <= maxAgeDays ? "fresh" : "stale";
}

export function applyFreshness(positions: LivePosition[], filter: FreshnessFilter, maxAgeDays: number,
                               nowMs = Date.now()): LivePosition[] {
  if (filter === "any") return positions;
  return positions.filter((p) => positionFreshness(p, maxAgeDays, nowMs) === filter);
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
