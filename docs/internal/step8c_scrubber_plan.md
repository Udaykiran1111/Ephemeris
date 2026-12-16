# Step 8c — Time scrubber and OEM-first Plan tab

Date: 2026-11-24. No database write. Preceded by the owner-approved db container recreate (below).

## DB container recreate (owner-approved)
- Before: `docker inspect` showed the running container on volume `ephemeris1_ephemeris_pgdata`, the same
  name compose resolves for service `db` (project `ephemeris1`). An unrelated older volume
  `ephemeris_ephemeris_pgdata` exists and was not touched.
- `docker compose up -d db` only (no `down`, never `-v`). Same volume after recreate.
- Counts identical before/after (`D:\Downloads\backups\counts_{before,after}_recreate.txt`): alerts 41,048;
  tle_history 660,318 (usable 660,317); entities 71,292; ingestion_runs 6; cases 1; audit_log 37,413;
  element_set_quarantine 1. `schema_migrations` 003…006.
- Port: `5432/tcp -> 127.0.0.1:5435` only (no 0.0.0.0 / IPv6 listener). API connected (ingestion OK,
  catalogue counts, positions).

## Time scrubber
- API: `GET /entities/positions/bulk?at=<ISO UTC>` (`backend/time_scrub.py`): must be within ±48 h of now
  (else 422), naive times rejected, snapped to a 60-s bucket. The bucket is the propagation time and part
  of the cache key; bounded LRU (24 entries, 15 min TTL). Headers `X-Propagated-At`, `X-Scrub-Cache`.
  Live requests (no `at`) unchanged.
- Measured: 17k active objects at +12 h — miss 1.64 s, hit 0.01 s; +49 h → 422.
- UI (`components/shell/TimeScrubber.tsx`): ±48 h slider (10-min steps), −1 h / +1 h, Live. Label:
  "propagated from latest element sets; accuracy falls with distance from epoch". Requests throttled to
  ~1/s (trailing), superseded requests aborted. Browser measurement: 100 slider moves in 5 s → 7 requests.
- The globe's Earth rotation and Sun follow the scrubbed time (otherwise positions at +12 h would be drawn
  over an Earth rotated for now).

## Plan tab (OEM-first)
- `POST /plan/provided-trajectory/screen` (`backend/plan/provided_screen.py`), read-only (screen runs with
  `conn=None`: no case escalation, no precedent writes).
  1. Freshness first: ingestion status (STALE stops here → CANNOT_SCREEN), then element-set ages at
     launch time for objects that can reach the altitude band; objects decayed before the epoch excluded.
  2. Sampled screen at the supplied states (no interpolation), radius ≥ 75 km (50 km × 1.5 for provided).
  3. Verdict: CLEAR → "No qualifying encounter in the available catalogue at this sampling resolution";
     CLOSE_APPROACH; CANNOT_SCREEN with reasons. Never "safe"/"cleared".
- Launch time locked to `reference_epoch_utc`, reason shown in the UI and API.
- Inline validation mirrors the server contract (TEME only, UTC epoch, units, t0 = 0, strictly
  increasing, ≤ 15 s gaps, magnitudes); server 422 details shown in the same list.
- OEM upload slot visible and disabled: "Disabled — arrives in Step 7".
- Vehicle simulator (machine planner) parked behind `VITE_ENABLE_LEGACY_TRAJECTORY_TIERS=true`.
- Examples are synthetic two-body arcs (epoch = current minute), labelled as such.

## Finding: real LEO screens return CANNOT_SCREEN today
Both browser screens (550 km and 3,000 km arcs) were CANNOT_SCREEN. Read-only diagnosis (550 km band,
14,897 objects): 122 objects have a newest element set older than 14 days (median 36 d, max 130 d: 95
payloads, 24 debris, 3 rocket bodies); 61 of them fail to propagate (e.g. STARLINK-1305, which had a decay
alert in October, SWIFT, FENGYUN 1C DEB). Pattern: objects that stopped receiving element sets about 36
days ago — likely re-entered, but not marked decayed because SATCAT has not been refreshed since ingestion
polling was switched off (Step 1). The rule (any in-band element set > 14 d blocks a verdict) is unchanged.
CLEAR and CLOSE_APPROACH rendering are covered by offline tests with a synthetic satellite, not by a live
screenshot. Options for the owner: an approved SATCAT refresh; or a reviewed "presumed decayed" exclusion.

## Tests
`tests/test_time_scrub.py` (5), `tests/test_provided_screen.py` (5, real sgp4 propagation of a synthetic
satellite). 171/171 offline; frontend build.
Screenshots `logs/screenshots/8c_*.png`.

## Moved (not deleted)
`frontend/src/components/shell/TimeScrubberPlaceholder.tsx` → `_to_delete/step8c/`.
