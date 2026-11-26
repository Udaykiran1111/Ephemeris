/**
 * Dependency-free checks for the window-strip logic (run by `npm run check`, which `npm run build` runs first).
 * Compiled with the project's own TypeScript and executed in node; no test framework is installed.
 */
import {
  CANNOT_TEXT, CLEAR_TEXT, LEGEND_TITLE, LOW_CONF_TEXT, NO_CLEAR_LINE, TIER_COLOUR, TIER_TEXT,
  binSeconds, closestIndex, describeBin, expandRuns, formatDuration, formatIst, formatUtc, noClearLine,
  percent, secondToIso, tierOf,
} from "./sweepStripModel";

let failures = 0;
let passed = 0;
function check(name: string, cond: boolean, detail = "") {
  if (cond) passed++;
  else { failures++; console.error(`FAIL ${name}${detail ? ": " + detail : ""}`); }
}
function eq<T>(name: string, a: T, b: T) {
  check(name, JSON.stringify(a) === JSON.stringify(b), `${JSON.stringify(a)} !== ${JSON.stringify(b)}`);
}

// tiers: < 10, 10-25, 25 to radius; none
eq("tier 0", tierOf(0), "A");
eq("tier 9.999", tierOf(9.999), "A");
eq("tier 10", tierOf(10), "B");
eq("tier 24.9", tierOf(24.9), "B");
eq("tier 25", tierOf(25), "C");
eq("tier 185", tierOf(185.5), "C");
eq("tier null", tierOf(null), null);
eq("tier NaN", tierOf(NaN), null);

// verdict runs
eq("runs", expandRuns([["CLOSE_APPROACH", 2], ["CANNOT_SCREEN", 1], ["CLEAR", 2]]),
   ["CLOSE_APPROACH", "CLOSE_APPROACH", "CANNOT_SCREEN", "CLEAR", "CLEAR"]);

// binning keeps the closest per pixel and the worst verdict; every second lands in exactly one pixel
const km = [30, null, 5, 50, null, null, 12, 40, null, 70];
const low = [null, 60, null, null, 2, null, null, null, null, null];
const v = expandRuns([["CLOSE_APPROACH", 1], ["CANNOT_SCREEN", 1], ["CLOSE_APPROACH", 2], ["CANNOT_SCREEN", 2],
                      ["CLOSE_APPROACH", 2], ["CLEAR", 1], ["CLOSE_APPROACH", 1]]);
const bins = binSeconds(km, low, v, 0, 9, 3);
eq("bins count", bins.length, 3);
eq("bins cover", bins.map((b) => [b.first, b.last]), [[0, 2], [3, 5], [6, 9]]);
eq("bin0 closest", [bins[0].minKm, bins[0].minIndex], [5, 2]);
eq("bin1 closest", [bins[1].minKm, bins[1].minIndex], [50, 3]);
eq("bin1 low", [bins[1].lowMinKm, bins[1].lowMinIndex], [2, 4]);
eq("bin2 verdict", bins[2].verdict, "CLOSE_APPROACH");
const one = binSeconds(km, low, v, 0, 9, 100);
eq("more pixels than seconds -> one per second", one.length, 10);
const cannot = binSeconds([null, null], [null, null], ["CANNOT_SCREEN", "CLEAR"], 0, 1, 1);
eq("worst verdict CANNOT over CLEAR", cannot[0].verdict, "CANNOT_SCREEN");
const zoom = binSeconds(km, low, v, 6, 7, 2);
eq("zoom range", zoom.map((b) => b.first), [6, 7]);

// closest
eq("closestIndex", closestIndex(km), 2);
eq("closestIndex empty", closestIndex([null, null]), null);

// time: UTC and IST (UTC+05:30), seconds from the window start
eq("secondToIso", secondToIso("2026-11-27T00:00:00Z", 1729), "2026-11-27T00:28:49Z");
eq("formatUtc", formatUtc("2026-11-27T00:28:49Z"), "2026-11-27 00:28:49 UTC");
eq("formatIst", formatIst("2026-11-27T00:28:49Z"), "2026-11-27 05:58:49 IST");
eq("formatIst day rollover", formatIst("2026-11-27T20:00:00Z"), "2026-11-28 01:30:00 IST");
eq("duration", formatDuration(5864), "1 h 37 min 44 s");
eq("duration 0", formatDuration(0), "0 s");
eq("duration 60", formatDuration(60), "1 min");
eq("percent", percent(6517, 7201), "90.5 %");

// the plain line above the banner
eq("no-clear line on", noClearLine(12597), NO_CLEAR_LINE);
eq("no-clear line off", noClearLine(0), null);
eq("no-clear wording", NO_CLEAR_LINE, "No time can be marked CLEAR in this orbit band with public data.");

// description text
const d = describeBin(bins[0], "2026-11-27T00:00:00Z", (n) => `OBJ ${n}`, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], low.map(() => 99));
check("describe tier", d.includes(TIER_TEXT.A) && d.includes("5.0 km") && d.includes("OBJ 3"), d);
check("describe span", d.startsWith("3 seconds in this pixel"), d);

// wording and palette rules
const texts = [CANNOT_TEXT, CLEAR_TEXT, LEGEND_TITLE, LOW_CONF_TEXT, NO_CLEAR_LINE, ...Object.values(TIER_TEXT), d];
for (const t of texts) {
  check(`no forbidden words: ${t.slice(0, 30)}`, !/\b(safe|safely|cleared|go\/no-go|no-go|window open|probability)\b/i.test(t), t);
}
for (const [tier, hex] of Object.entries(TIER_COLOUR)) {
  const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
  check(`tier ${tier} colour is not green`, !(g > r && g > b), hex);
}

console.log(`sweepStripModel checks: ${passed} passed, ${failures} failed`);
if (failures) throw new Error(`${failures} check(s) failed`);
