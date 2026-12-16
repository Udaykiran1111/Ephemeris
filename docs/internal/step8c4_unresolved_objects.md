# Step 8c-4 — "Screened with N unresolved objects"

Date: 2026-11-24. Owner decision: option 2. The 14-day rule is unchanged and nothing is excluded.
No database write in this step.

## Verdict order (`backend/plan/provided_screen.py`)
Freshness gate first (ingestion STALE → CANNOT_SCREEN, as before), then over ALL in-band objects:
1. **CLOSE_APPROACH** — an approach inside the screening radius by an object whose element set is resolved
   (≤ 14 d old at the screen, readable, epoch not after the screen, propagates at every sample).
2. **CANNOT_SCREEN** — any in-band object is unresolved (stale > 14 d, epoch after the screen, unreadable
   epoch, or does not propagate), or the screen itself failed (e.g. empty catalogue).
3. **CLEAR** — only when no in-band object is unresolved. CLEAR is never shown while unresolved objects exist.

Unresolved objects are still propagated and screened. Their approaches are returned separately
(`low_confidence_encounters`, UI card "Stale elements — low confidence") and never set the verdict on their own.
`evaluate_launch_conjunctions` now also returns the per-object lists behind its existing warnings
(`stale_norads`, `future_epoch_norads`, `unreadable_epoch_norads`, `unpropagated_norads`); its `screenable`
flag and warnings are unchanged.

## Banner and unresolved list
- Banner: "Cannot be CLEAR: N object(s) have element sets older than 14 days; for M of them the CelesTrak
  feeds Ephemeris fetches publish nothing newer." (+ a clause for other unresolved categories if any.)
- Expandable list: NORAD, name, type, last epoch, age, reason, and CelesTrak feed status ("in a fetched feed;
  nothing newer published" / "not in any fetched group"). Fetched groups are listed once above the table;
  the full reason text is in the API and on hover.
- Feed membership: `entities.last_seen` ≥ the first staged-pipeline fetch. The pipeline upserts every valid
  feed record with `last_seen = now()` (duplicates included); the legacy loaders that also set it are
  disabled (Step 1) and the SATCAT stage never sets it. Fetched groups come from `ingestion_runs`
  (element-set rows only).

## Live results (API, read-only; examples use the current minute as epoch)
| run | verdict | resolved approaches | low-confidence | unresolved (N) | nothing newer (M) |
|---|---|---|---|---|---|
| 550 km, 12:49 UTC | CANNOT_SCREEN | 0 | 0 | 24 | 8 |
| 550 km, 12:55 UTC (screenshot) | CLOSE_APPROACH — GEESAT-1 08 (52792), 73.3 km at t+15 s | 1 | 0 | 24 | 8 |
| 3,000 km, 12:51 / 12:58 UTC | CANNOT_SCREEN | 0 | 0 | 72 | 42 |
N and M match the Step 8c-3 membership analysis (24/8 and 72/42).

## Tests (`tests/test_provided_screen_unresolved.py`, real sgp4 propagation of synthetic satellites)
- resolved close approach wins even with unresolved objects present (banner still shown);
- a stale object passing at 2 km alone → CANNOT_SCREEN, listed only as low confidence;
- an unresolved object far away still blocks CLEAR;
- CLEAR only with no unresolved objects (no banner);
- banner N/M counts and per-object feed reasons;
- "safe" and "cleared" never appear in statement, reasons, banner, unresolved list or notes for any outcome.
183/183 offline; frontend build.

## Screenshots (`logs/screenshots/`, gitignored)
`8c4_plan_550_banner.png`, `8c4_plan_550_unresolved_list.png`, `8c4_plan_550_unresolved_list_end.png`,
`8c4_plan_3000_banner.png`, `8c4_plan_3000_unresolved_list.png`, `8c4_plan_3000_unresolved_list_end.png`.
