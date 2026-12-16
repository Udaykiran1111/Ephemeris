# Step 8a — Charts, alerts PDF, labels, footer

Date: 2026-11-24 (Asia/Kolkata). No database change. Design reference (`design_ref/`, gitignored) used for
layout patterns only in 8b/8c; 8a changes are content and correctness.

## Object detail charts (`frontend/src/components/charts/ElementHistoryCharts.tsx`)
Root causes of the flat/clipped 30-day charts: 30 px y-axis (labels cut), hidden categorical x-axis built
from `toLocaleDateString()` strings (gaps hidden, same-day samples merged), monotone smoothing (invented
wiggles), perigee+apogee on one 80 px axis, and a silent fallback to older element sets under a
"last 30 days" title.

Now: three single-series small multiples (perigee, apogee, inclination — never a dual axis), real UTC time
axis (day ticks, or day+hour ticks for short spans), sized y-axes with units, straight segments with an
8 px marker per element set, minimum y-span 5 km / 0.01°, Δ readout, tooltip (date, value, TLE/OMM),
table view, and a window label derived from the returned epochs. The history API now returns
`element_format` and documents its fallback.

Colour: one categorical colour (dark slot 1 `#3987e5`), validated with the dataviz validator against the
panel surface (all checks pass, contrast ≥ 3:1).

## Alerts PDF (`backend/alert_report.py`)
Page 1: title and scope · ingestion-status banner (word + colour bar + reasons) · summary tiles ·
Critical/High per day (weekly beyond 31 days), stacked, totals above columns, legend · alerts by rule
(direct labels). Then tables per rule capped at 25 rows with "+N more"; experimental maneuver appendix
(capped 15); methods & limitations footer with suppression counts on every page. Empty windows state the
fact instead of drawing empty axes. `render()` is pure and tested from fixtures.

Colour check (dataviz validator): Critical `#d03b3b` / High `#ec835a` (status palette) — deutan ΔE 13.9,
normal-vision ΔE 15.7, PASS; High is < 3:1 on white, so totals and a legend are always shown and every
severity cell carries the word (relief rule).

## Labels and footer
- Footer: live ingestion status, newest Critical/High alert, "Public catalogue data (CelesTrak TLE/OMM) ·
  screening, not operational". Removed: static "[SYSTEM NORMAL]", audit-line ticker,
  "EPH_V2.1 // NOTIONAL DATA DEMONSTRATION". `audit_log` table and logging unchanged.
- "Rocket bodies currently trackable" (read the active tier, which holds payloads only → 0) →
  "Rocket bodies in orbit (catalogue)" from `/catalog/counts`.

## Findings (not changed)
- Alert 403425 (CLUSTER II-FM8, NORAD 26464): stored perigee −101.5 km; its published element sets
  derive negative perigees (07-27 → 08-26). Physically impossible; the decay rule rated it High.
- The 14-day alerts window is empty: the newest alert is from 2026-10-19 because the alert-writing loops
  have not run since.

## Verification
149/149 offline tests (incl. 7 PDF tests); frontend build. Real browser: headless Chrome via the DevTools
protocol, throwaway profile, backend run with `ENABLE_BACKGROUND_JOBS=false` and `SEED_DEMO_DATA=false` for
that process only (startup log confirmed loops skipped). Screenshots and PDFs in `logs/screenshots/`
(gitignored): `8a_workspace.png`, `8a_object_ISS*.png`, `8a_object_CLUSTER_II-FM8*.png`,
`8a_alerts_tab.png`, `8a_footer.png`, `8a_alerts_report_{336,2160}h[_pN].{pdf,png}`.
