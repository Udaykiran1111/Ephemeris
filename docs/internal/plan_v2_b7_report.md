# Plan V2, step B7: window strip in the Plan tab (2026-11-26)

Design: `docs/internal/plan_v2_design.md` § 6.1. Built in the frontend.

The backend changed only for fields the UI needs, all in the sweep summary:
- `low_confidence_closest_per_second`: the closest **unresolved** approach per second, including station-keeping objects;
- `verdict_runs`: the per-second verdicts, run-length encoded;
- `objects_lookup`: name, type and unbounded cause for every NORAD id in the two per-second series.

## 1. What the Plan tab shows

- **Mode toggle** in the header: "Locked time (V1 TEME / OEM)" (unchanged) or "Sliding window (V2 Earth-fixed)".
- **Sliding window: input.**
  - A V2 file (upload or paste), checked by `POST /plan/v2/validate`. The summary shows the states, duration, max gap, the distance of point 0 from the site, and SYNTHETIC where applicable.
  - The liftoff window in UTC, with IST alongside. The fields start from the supplier's declared window, and the deployment's sweep limit is stated.
  - The fixed-azimuth assumption is stated next to the run button.
  - Run, a progress bar (time blocks) and Cancel, through `POST /plan/v2/sweeps` and polling of `GET /plan/v2/sweeps/{id}`.
- **Sliding window: result**, top to bottom:
  1. **The 18 SDS warning**, the server's text, on a black box with a hatch-coloured border. It is shown before any result too, and repeated above any per-second detail.
  2. **Chips:** "Planning pre-check — TLE-based screening, not operational", the **radius model name** (`radius-v3 · element sets ≤ 14 d`, with the full model label on hover), and "SYNTHETIC TRAJECTORY — not a real vehicle" where applicable.
  3. **The plain line** "No time can be marked CLEAR in this orbit band with public data." whenever the window has unresolved objects. It sits **above** the existing banner.
  4. The cannot-be-CLEAR banner (server text), then the window statement.
  5. Three counters: Inside screening radius / Cannot be CLEAR / No qualifying encounter, as seconds and shares; then the tier counts.
  6. **The strip** (canvas, pure black):
     - **Row 1:** per liftoff second, the closest approach by **resolved** objects. Tier A (< 10 km) dense cross-hatch, B (10–25 km) diagonal hatch, C (25 km to radius) sparse diagonal hatch, CANNOT_SCREEN seconds dotted, CLEAR plain neutral.
     - **Row 2:** low confidence, the closest **unresolved** approach (stale, manoeuvring or drag-affected, or over 300 km), with the same hatch densities in grey.
     - **Axis and legend:** a UTC/IST axis, and a legend that carries a text label for every swatch.
     - **When a pixel covers several seconds,** it shows the closest of them. The tooltip line names the seconds in the pixel, the tier, the distance and the object.
     - **Interaction:**
       - pointing reads a second, with a live text line;
       - the arrow keys move along the strip, and Enter opens a second;
       - clicking opens the V1-shaped detail for that second (`GET …/at`), with the warning repeated;
       - dragging zooms, and "Show whole window" resets.
  7. **Closest lines:** the closest approach inside the radius, and the **closest low-confidence approach**, each with the object and its cause, the liftoff time in UTC and IST, and "Never blocking" on the second.
  8. **Blocked intervals** (inside the screening radius): start and end in **UTC and IST**, length, object count, and the closest object with its miss distance, T+, radius and element-set age. Twelve rows are shown, then "Show all".
  9. **Low-confidence intervals**, kept separate and labelled "never blocking". Their objects read "listed within 75 km (no radius claimed)".
  10. **Footnotes:** the fixed-azimuth assumption, the frame-conversion bound, the radius model, the not-screened sentence, and the window in UTC and IST.

**Rules held:** no green anywhere in the new UI, and never "safe" or "cleared". Colour is always backed by hatch density and text. Backgrounds are pure black (`bg-black`; the canvas is filled `#000000`). The existing palette is used: tier A `#e66767`, tier B `#ec835a`, tier C sand `#c9b48c`, low confidence grey `#9aa3b8`.

## 2. Checks

- **`npm run check`** (run first by `npm run build`): 45 dependency-free checks of the strip logic (`sweepStripModel.check.ts`), compiled by the project's own `tsc` and run in node.
  - They cover tier boundaries, verdict-run expansion, binning (the closest per pixel, the worst verdict, every second in exactly one pixel, zoom), the closest index, UTC/IST formatting including day rollover, durations, the plain-line rule and its exact wording, the description text, and no forbidden words or green tier colours.
  - No new npm packages.
- **`tests/test_frontend_sweep_ui.py`** (8 tests, in the offline suite):
  - no forbidden words or green classes/hex in the new source (comments excluded);
  - pure-black backgrounds only;
  - the plain line is rendered above the banner;
  - the radius model name and the UTC/IST interval times are shown;
  - tier patterns plus text;
  - the build runs the checks;
  - the dev preview is excluded from production builds;
  - fixtures are never under `public/`.
- **Results:** suite **491/491**; frontend build OK, including the checks; `tsc` clean.
- **Production bundle check:** no fixture, preview code or catalogue data in `dist/`. Found during this step: fixtures first placed under `frontend/public/` would have been copied into every build. They were moved to git-ignored `frontend/dev-fixtures/` and a test now guards this.

## 3. Screenshots (headless Chrome, dev-only preview route)

The preview route is `/dev/sweep-preview?state=…`, development builds only. It renders the real results component from summaries of **read-only, shared-scope sweeps of SYNTHETIC trajectories** on the live catalogue, written by `tools/plan_v2/ui_fixtures.py` to git-ignored `frontend/dev-fixtures/`. Nothing was stored in the database. Files: `logs/screenshots/b7_strip_*.png` (git-ignored).

- **CLOSE_APPROACH-heavy** (`b7_strip_close.png`, plus 2× detail `b7_strip_close_detail.png`): the 550 km synthetic ascent, 2 h window.
  - **Top:** the warning, then the three chips, then "No time can be marked CLEAR in this orbit band with public data." above the banner ("26 … older than 14 days; … 11,847 … manoeuvring or drag-affected …; 724 … over 300 km").
  - **Counters:** 6,517 s (90.5 %) inside the radius, 684 s (9.5 %) cannot be CLEAR, 0 s no qualifying encounter.
  - **Strip:** row 1 is almost entirely hatched. Sparse sand hatch dominates (25 km to radius, 74.8 %), with frequent orange diagonal (10–25 km) and short red cross-hatched columns (< 10 km), plus a few dotted columns in the first 25 minutes. Row 2 (grey) is hatched across nearly the whole window: Starlink-type unresolved objects.
  - **Closest lines:** "Closest approach inside the radius: 1.4 km — STARLING 4 (NORAD 57386), liftoff 2026-11-27 01:16:16 UTC / 06:46:16 IST" and "Closest low-confidence approach (unresolved object): 1.1 km — STARLINK-31451 (NORAD 59366, station-keeping constellation or crewed station), … 00:28:49 UTC / 05:58:49 IST. Never blocking."
  - **Tables:** 52 blocked intervals (the first, 00:00:07–00:00:26 UTC / 05:30:07–05:30:26 IST, COSMOS 2251 DEB at 43.4 km) and 22 low-confidence intervals.
- **CANNOT_SCREEN-heavy** (`b7_strip_cannot.png`): a 2,500 km synthetic ascent, same window.
  - **Counters:** 1,399 s (19.4 %) inside the radius, 5,802 s (80.6 %) cannot be CLEAR, 0 s no qualifying encounter.
  - **Strip:** row 1 is mostly dotted (cannot be CLEAR), broken by isolated hatched columns. Some of those are 185.5 km radii for 3–7-day-old Fengyun debris. Row 2 shows scattered grey hatching.
  - **Tables:** 43 blocked intervals (mostly single objects, 15–63 s long) and 111 low-confidence intervals (Starlink and OneWeb, "listed within 75 km (no radius claimed)").
  - **Closest:** COSMOS 2251 DEB at 2.8 km inside the radius; STARLINK-6376 at 1.9 km low-confidence.
- **No data** (`b7_strip_empty.png`): the warning box, then "No sweep yet. Choose a V2 trajectory and a liftoff window, then run the sweep. The result is a planning pre-check per liftoff second; nothing is stored." on black. No strip, counters or tables.

**Not covered:** the input column and the live job flow (validate → run → progress → result → click a second) were not exercised in a browser, because that needs the API running against the database (its startup writes demo seed rows). They are type-checked and use the endpoints already tested in B5.

## 4. Notes

- **Summary size:** a 2-h summary is about 0.5–0.75 MB of JSON (two per-second series and the lookup). A 6-h window is about three times that. That is acceptable for one result, and B6 persistence should store it compressed.
- **The strip is drawn from the per-second closest approach only.** A second with two objects shows the nearer one; the per-second detail lists them all.
