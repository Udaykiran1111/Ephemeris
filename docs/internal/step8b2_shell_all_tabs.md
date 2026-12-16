# Step 8b-2 — Shell on every tab, scrolling, incident sources, decay guard

Date: 2026-11-24. Migration 006 and the invalid-elements data action were **applied to live after owner
approval** (see "Live application" below).

## Shell on all tabs
- Globe stays mounted behind every tab; on Alerts, Cases, Data & AI and Plan it is dimmed (70 % overlay).
- Alerts: glass work panel (560 px) left; icon rail + object side panel right (opens with the tab).
- Cases: glass work panel (760 px, list + detail) left; icon rail + object side panel right.
- Data & AI and Plan: one large glass panel each, edge to edge under the tab bar. Plan content is unchanged
  until 8c (OEM-first rework).
- Fixed: Tailwind classes with non-existent opacity steps (`white/8`, `white/12`, `white/4`, `white/6`,
  `white/35`) generated nothing — Data & AI dividers rendered solid white and the active tab had no fill.

## Scrolling
- Objects list and side-panel body are `flex-1 min-h-0 overflow-y-auto` inside fixed-height panels, with a
  visible thin scrollbar (`.panel-scroll`). Alerts and Cases lists fill their panel instead of `max-h-[50vh]`.
- Verified in the browser: Objects list 4,698 px content in a 438 px viewport scrolled to the end; object
  detail 1,026 px in 698 px scrolled to the end. (Screenshots hide scrollbars: headless flag.)

## Incident sources
- `backend/rag.py` `INCIDENT_SOURCES`: one public page per seed record, recorded only where the page was
  checked on 2026-11-24 (HTTP 200 and the text names the event):
  - `nudol-2021` → https://en.wikipedia.org/wiki/Kosmos_1408
  - `china-asat-2007` → https://en.wikipedia.org/wiki/2007_Chinese_anti-satellite_missile_test
  - `kosmos-2542-2543-2019-2020`, `sj-21-2022`, `starlink-collision-avoidance` → none (pages 404 or only a
    list page) — the UI says "No source recorded for this record."
- Every retrieved hit carries `source_url`; object details return `rag_incident_source_url`.
- Object pages shortlist with a loose distance (1.5, top 5) because the name/NORAD mention decides; the
  assistant keeps the strict 0.55 cutoff. Live check: FENGYUN 1C → china-asat-2007 with source; SJ-21 →
  sj-21-2022, no source; ISS and FENGYUN 1C DEB → none.

## Decay guard and migration 006
- `backend/anomaly.py`: `perigees_physically_valid` — a decay pair with any perigee below 0 km is skipped
  and logged (invalid element set). Tests: `tests/alerting/test_decay_invalid_perigee.py`.
- `db/migrations/006_suppress_reason_invalid_elements.sql` (+ `.down.sql`): adds `invalid_elements` to the
  suppressed_reason CHECK. `006_data_suppress_invalid_elements.sql`: guarded suppression of 403425, 396857 and 396858 (one
  signature check per alert; all must match or nothing changes).
- First scratch dry run (`ephemeris_scratch_003`, 403425-only version): 006 re-runnable; data action suppressed 403425 only; second run aborts on the guard;
  down refuses while the reason is in use; unknown reasons still rejected.
- The owner extended the action to the two other negative-perigee decay alerts: 396857 (CLUSTER II-FM7,
  −11.05 → −36.449 km) and 396858 (CLUSTER II-FM8, 29.914 → −8.816 km).
- Re-rate tool preserves `invalid_elements` (not a derived reason); PDF footer counts it.

## Verification
161/161 offline tests; frontend build. Browser: headless Chrome, backend with `ENABLE_BACKGROUND_JOBS=false`
and `SEED_DEMO_DATA=false` for that process only. Screenshots `logs/screenshots/8b2_*.png`.

## Live application (owner-approved)
1. pg_dump `D:\Downloads\backups\ephemeris_pre006_20261124_164745.sql`: 414,892,239 bytes, 16 `CREATE TABLE`,
   "PostgreSQL database dump complete" trailer.
2. Restored into `ephemeris_scratch_006` (0 restore errors, 41,048 alerts = live). There: the data action is
   rejected before 006 (constraint), 006 applies, the action suppresses exactly the 3 alerts, and a second
   run aborts on the guard.
3. Live: 006 applied (`schema_migrations` 003,003b,004,005,006), then the data action. Before → after:
   unsuppressed 2,462 → 2,459; `invalid_elements` 0 → 3; all other reasons and the total (41,048) unchanged;
   the 3 alerts keep status `open`, severity `high` and their values.
4. Fresh-install check (`ephemeris_scratch_freshinit_006`): schema + 002…006 in mount order → 006 recorded,
   constraint includes `invalid_elements`.

## Should the decay rule skip entities with a decay_date? — finding, no change made
Read-only, live: 2,386 decay alerts; 170 are for entities that now have a SATCAT `decay_date`.
- All 170 were raised **before** the object decayed (current epoch → decay date: median 4 days, 90th
  percentile 16 days, max 64 days); none after. 40 of them are still in the default Critical/High view.
- No entity has a usable element set dated after its decay date (0 of 35,701 entities with a decay date).
- So skipping entities with a decay_date would hide the rule's confirmed true positives (objects that then
  re-entered) and would not stop any new false alert, since decayed objects stop receiving element sets.
- Both CLUSTER II objects behind the suppressed alerts did re-enter (FM7 2026-08-31, FM8 2026-09-01), 5–15
  days after their last element sets. The perigee values are still impossible (the element sets are
  invalid), but the decay signal was real.
- Recommendation (not implemented): keep the rule as is; optionally add a defensive skip only when
  `decay_date` is earlier than the current element set's epoch (currently 0 cases), and treat
  "perigee < 0 km on a re-entering object" as an invalid-elements note rather than an alert.

## docker-compose / .dockerignore
- DB port bound to `127.0.0.1:5435:5432`; obsolete `version:` removed; 006 mounted (fresh volumes only).
  The running container still publishes `0.0.0.0:5435` until it is recreated (`docker compose up -d db`;
  the data volume is kept) — not done, awaiting owner go-ahead.
- `.dockerignore` already excluded `.env`, `**/.env`, `.env.*`, `logs/`, `archive/`; added `backups/`,
  `**/backups/`, `*.dump`, `design_ref/`.
