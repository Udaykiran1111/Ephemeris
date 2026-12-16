# Step 4 — Alerts: severity, suppression, lifecycle (evidence record)

Date: 2026-11-24 (Asia/Kolkata); live actions 2026-11-23 UTC.

## Model (`backend/alerting/severity.py`, `severity-v2`)
| rule | severity |
|---|---|
| conjunction_risk | CRITICAL < 1 km; HIGH 1–5 km; → MEDIUM if either element set > 3 d old at alert time (or unknown), or **co-deployed cluster** (same launch `YYYY-NNN` and relative speed at closest approach ≤ 10 m/s) |
| co_orbital_proximity | HIGH; → MEDIUM if co-deployed cluster |
| orbit_decay_anomaly | HIGH if perigee < 200 km, else MEDIUM |
| maneuver_detected | MEDIUM, labelled Experimental |
| catalog_gap | INFO; replaced by one ingestion status (`GET /ingestion/status`) |

Default views (API, UI, alerts PDF): CRITICAL + HIGH, unsuppressed. Conjunction-type alerts carry
"TLE-based screening, not operational". Same-assembly pairs are suppressed (registry ISS/CSS modules,
or co-moving < 1 km and < 1 m/s for the whole window); co-deployed clusters are downgraded, not suppressed.

## Live sequence
1. Dump `D:\Downloads\backups\ephemeris_pre004_20261123T2019Z.sql` — 399,903,620 B, 16 CREATE TABLE,
   view present, "dump complete" trailer, sha256 aa925947…dbae.
2. 004 applied (0.6 s): 9 columns, 5 checks, 2 indexes; statuses unchanged (4 acknowledged / 41,044 open).
3. Backfill `severity-v1` (41,048 rows) → default view 55.
4. Review of the unsuppressed conjunctions found (a) the v1 backfill measured element age with element
   sets *fetched after* the alert; corrected to `epoch <= created_at AND fetched_at <= created_at`;
   (b) NOVA-1 / RAFS / MARINA are one launch (2026-156BD/BE/BG) drifting at 3–4 m/s.
   Added the co-deployed rule as `severity-v2` and re-rated all rows (`--rerate`), scratch first.
5. Live after re-rate: all 41,048 on severity-v2; default view **50** (48 decay HIGH, 2 co-orbital HIGH, 0 CRITICAL).
   Log: `logs/snapshots/severity_v2_rerate_live.txt` (gitignored).
6. Skipped by decision: `004_data_close_legacy_dismissed.sql` (0 dismissed rows on live).

## Open finding (not changed)
IMAGE / KUIPER-00502 alerts (396844–396849, stored miss 3.420 km, Aug 14) cannot be reproduced from any
stored element set: recomputed minimum ≈ 28,966 km, never < ~11,800 km in 24 h. The two conjunction_risk
rows are MEDIUM (stale, 9.6 d); the two co_orbital_proximity rows remain HIGH because that rule has no
age downgrade in the approved table. Needs a decision.

## Other changes
- API: `GET /alerts` defaults; `POST /alerts/{id}/acknowledge`, `POST /alerts/{id}/close` (reason required);
  legacy PATCH accepts only `acknowledged`; `GET /ingestion/status`.
- Writers store severity; conjunction watchlist by NORAD ids (was `ILIKE '%ISS%'`); catalog_gap no longer written.
- Both PDFs use stored/classified severity; alerts PDF Critical/High only (layout redesign = Step 8).
- API refuses to start (and to sign/verify tokens) when JWT_SECRET is unset/placeholder unless
  `EPHEMERIS_ALLOW_DEV_JWT_SECRET=1`.
- Frontend alerts panel: ingestion banner, severity badges/reasons, labels, acknowledge/close-with-reason.
- Tests: route checks now walk included routers (FastAPI 0.140 hides them from `app.routes`; the Step 1
  "delete-mock removed" check had been vacuous).
