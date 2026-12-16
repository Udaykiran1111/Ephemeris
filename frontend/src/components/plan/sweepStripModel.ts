/**
 * Plan V2 window strip: pure logic (no React, no DOM), so it can be checked without a browser.
 * Design: docs/internal/plan_v2_design.md section 6.1.
 *
 *   Tier A  < 10 km          dense cross-hatch
 *   Tier B  10–25 km         diagonal hatch
 *   Tier C  25 km to radius  sparse diagonal hatch
 *   CANNOT_SCREEN second     dotted, no fill  ("cannot be CLEAR: unresolved objects")
 *   CLEAR second             plain neutral    ("no qualifying encounter at this sampling resolution")
 *
 * One pixel may cover several seconds: it shows the CLOSEST of them (the worst tier).
 * Times are shown in UTC and IST (Asia/Kolkata, UTC+05:30).
 */

export type Tier = "A" | "B" | "C";
export type Verdict = "CLOSE_APPROACH" | "CANNOT_SCREEN" | "CLEAR";

export const TIER_TEXT: Record<Tier, string> = {
  A: "inside radius: under 10 km",
  B: "inside radius: 10–25 km",
  C: "inside radius: 25 km to radius",
};
export const CANNOT_TEXT = "cannot be CLEAR: unresolved objects";
export const CLEAR_TEXT = "no qualifying encounter at this sampling resolution";
export const LOW_CONF_TEXT =
  "unresolved objects (stale, manoeuvring or drag-affected, or radius over 300 km) – low confidence; never blocking";
export const NO_CLEAR_LINE = "No time can be marked CLEAR in this orbit band with public data.";
export const LEGEND_TITLE = "Closest approach inside the screening radius, per liftoff second";

/** Strip colours: secondary to the hatch density and the text. Never green. */
export const TIER_COLOUR: Record<Tier, string> = { A: "#e66767", B: "#ec835a", C: "#c9b48c" };
export const LOW_CONF_COLOUR = "#9aa3b8";
export const NEUTRAL_COLOUR = "#3a4250";
export const CANNOT_COLOUR = "#8a93a3";

export function tierOf(km: number | null | undefined): Tier | null {
  if (km === null || km === undefined || !Number.isFinite(km)) return null;
  if (km < 10) return "A";
  if (km < 25) return "B";
  return "C";
}

export function expandRuns(runs: [Verdict, number][]): Verdict[] {
  const out: Verdict[] = [];
  for (const [v, n] of runs) for (let i = 0; i < n; i++) out.push(v);
  return out;
}

export interface Bin {
  first: number;            // first second index in this pixel
  last: number;             // last second index (inclusive)
  minKm: number | null;     // closest resolved approach among these seconds
  minIndex: number | null;  // the second that holds it
  lowMinKm: number | null;  // closest unresolved (low-confidence) approach
  lowMinIndex: number | null;
  verdict: Verdict;         // worst verdict in the pixel: CLOSE_APPROACH > CANNOT_SCREEN > CLEAR
}

const RANK: Record<Verdict, number> = { CLEAR: 0, CANNOT_SCREEN: 1, CLOSE_APPROACH: 2 };

/** Aggregate seconds [from, to] (inclusive) into `width` pixels; each pixel keeps the closest approach. */
export function binSeconds(
  km: (number | null)[], lowKm: (number | null)[], verdicts: Verdict[], from: number, to: number, width: number,
): Bin[] {
  const n = Math.max(0, to - from + 1);
  const w = Math.max(1, Math.min(width, n));
  const bins: Bin[] = [];
  for (let p = 0; p < w; p++) {
    const first = from + Math.floor((p * n) / w);
    const last = from + Math.floor(((p + 1) * n) / w) - 1;
    let minKm: number | null = null, minIndex: number | null = null;
    let lowMinKm: number | null = null, lowMinIndex: number | null = null;
    let verdict: Verdict = "CLEAR";
    for (let i = first; i <= last; i++) {
      const v = km[i];
      if (v !== null && v !== undefined && (minKm === null || v < minKm)) { minKm = v; minIndex = i; }
      const lv = lowKm[i];
      if (lv !== null && lv !== undefined && (lowMinKm === null || lv < lowMinKm)) { lowMinKm = lv; lowMinIndex = i; }
      const vd = verdicts[i] ?? "CLEAR";
      if (RANK[vd] > RANK[verdict]) verdict = vd;
    }
    bins.push({ first, last, minKm, minIndex, lowMinKm, lowMinIndex, verdict });
  }
  return bins;
}

/** Index of the closest non-null value, or null. */
export function closestIndex(values: (number | null)[]): number | null {
  let best: number | null = null;
  for (let i = 0; i < values.length; i++) {
    const v = values[i];
    if (v !== null && v !== undefined && (best === null || v < (values[best] as number))) best = i;
  }
  return best;
}

export function secondToIso(windowStartIso: string, k: number): string {
  const t = Date.parse(windowStartIso) + k * 1000;
  return new Date(t).toISOString().replace(".000Z", "Z");
}

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

/** "2026-11-27 00:28:49 UTC" */
export function formatUtc(iso: string): string {
  const d = new Date(Date.parse(iso));
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} UTC`;
}

/** "2026-11-27 05:58:49 IST" (Asia/Kolkata is UTC+05:30 all year; no daylight saving). */
export function formatIst(iso: string): string {
  const d = new Date(Date.parse(iso) + 330 * 60 * 1000);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} IST`;
}

/** "1 h 37 min 44 s" */
export function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = seconds % 60;
  return [h ? `${h} h` : "", m ? `${m} min` : "", s || (!h && !m) ? `${s} s` : ""].filter(Boolean).join(" ");
}

export function percent(part: number, total: number): string {
  return total ? `${((100 * part) / total).toFixed(1)} %` : "–";
}

/** The plain line above the banner, shown when the window has unresolved objects. */
export function noClearLine(unresolvedTotal: number): string | null {
  return unresolvedTotal > 0 ? NO_CLEAR_LINE : null;
}

/** Description of one pixel for the tooltip / screen reader. */
export function describeBin(
  b: Bin, windowStartIso: string, nameOf: (norad: number | null) => string,
  norads: (number | null)[], lowNorads: (number | null)[],
): string {
  const span = b.last > b.first ? `${b.last - b.first + 1} seconds in this pixel; ` : "";
  const when = formatUtc(secondToIso(windowStartIso, b.minIndex ?? b.first));
  let main: string;
  if (b.minKm !== null) {
    const tier = tierOf(b.minKm) as Tier;
    main = `${TIER_TEXT[tier]} — closest ${b.minKm.toFixed(1)} km, ${nameOf(norads[b.minIndex as number])}`;
  } else if (b.verdict === "CANNOT_SCREEN") {
    main = CANNOT_TEXT;
  } else {
    main = CLEAR_TEXT;
  }
  const low = b.lowMinKm !== null
    ? `; low confidence: ${b.lowMinKm.toFixed(1)} km, ${nameOf(lowNorads[b.lowMinIndex as number])}`
    : "";
  return `${span}${when}: ${main}${low}`;
}
