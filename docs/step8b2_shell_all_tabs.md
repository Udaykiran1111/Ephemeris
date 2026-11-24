# Step 8b-2 — Shell on every tab, scrolling, incident sources, decay guard

Date: 2026-11-24. **Live database unchanged.** Migration 006 and its data action are proposed only
(dry-run on scratch `ephemeris_scratch_003`); they wait for owner approval and a fresh pg_dump.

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

## Decay guard and migration 006 (proposed)
- `backend/anomaly.py`: `perigees_physically_valid` — a decay pair with any perigee below 0 km is skipped
  and logged (invalid element set). Tests: `tests/alerting/test_decay_invalid_perigee.py`.
- `db/migrations/006_suppress_reason_invalid_elements.sql` (+ `.down.sql`): adds `invalid_elements` to the
  suppressed_reason CHECK. `006_data_suppress_invalid_elements_403425.sql`: guarded suppression of 403425.
- Scratch dry run: 006 re-runnable; data action suppresses 403425 only; second run aborts on the guard;
  down refuses while the reason is in use; unknown reasons still rejected.
- Live read-only finding: two more decay alerts have negative perigees — 396857 (CLUSTER II-FM7, −11.1 →
  −36.4 km) and 396858 (CLUSTER II-FM8, 29.9 → −8.8 km). Not included; awaiting the owner's decision.
- Re-rate tool preserves `invalid_elements` (not a derived reason); PDF footer counts it.

## Verification
161/161 offline tests; frontend build. Browser: headless Chrome, backend with `ENABLE_BACKGROUND_JOBS=false`
and `SEED_DEMO_DATA=false` for that process only. Screenshots `logs/screenshots/8b2_*.png`.
