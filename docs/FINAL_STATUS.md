# Ephemeris: where things stand (2026-12-06)

Written for the owner, in plain language. Details are in the linked documents.

## What the product does

Ephemeris is a web app that shows every tracked object in Earth orbit on a 3-D globe. It is built from
**public** orbital data: element sets (TLE/OMM) and the satellite catalogue (SATCAT) from CelesTrak. On top of
that it offers:

- **Globe and search.** Find an object by name or NORAD number. Filter by Active, Debris, Rocket bodies,
  Constellations, and by how fresh the data is. An inspector shows where each number came from.
- **Launch screening (Plan).**
  - V1 screens one supplied trajectory (TEME JSON or a CCSDS OEM file) at one launch time.
  - V2 sweeps every second of a launch window for an Earth-fixed ascent trajectory.
  - Each result is **Close approach**, **Cannot be CLEAR** or **No qualifying encounter**, always with the
    18 SDS warning, and is stored, reopenable and exportable.
- **Alerts and cases.** Rule-based alerts (orbit decay, manoeuvre heuristic, close approaches) and a small case
  workflow for analysts.
- **Assistant.** Answers only from Ephemeris records and a small curated incident set. Otherwise it says
  "Not found in Ephemeris records".

It is a **planning pre-check**, TLE-based, **not operational**, and **not for safety-of-life use**. It never
computes a collision probability. The `/scope` page ("What Ephemeris is — and isn't") says this to users.

## What has been validated, and how

| Area | How | Result |
|---|---|---|
| Code behaviour | 715 offline unit and integration tests; frontend production build | all pass |
| Honesty wording | Permanent lint (`tests/test_honesty_lint.py`) over API texts, the frontend source and build, and generated PDFs: never "safe", "cleared", "go/no-go", "window open" or a probability value | passes; one page sentence fixed |
| Manual test guide | `tools/qa/run_guide_checks.py` automates the API side of `docs/TEST_GUIDE.md` sections 1–5, 7, 8 and 9. Live data read-only; screens and sweeps on a scratch copy; no network | **86 pass, 0 fail**. One small defect found and fixed: a reopened screen's timestamps were formatted differently |
| UI views | Headless-browser screenshots on localhost only (`logs/screenshots/s2_*.png`): Constellations chip, Fresh / Stale filters, inspector with the data source, footer in both monitor states, V1 synthetic result with the 18 SDS warning, saved screen + Export, V2 sweep, `/scope` | captured; no external host contacted |
| ISS position | Ephemeris's live ISS position vs an independent WGS84 conversion of the same element set (`run_guide_checks` 9.x) | within the guide's tolerances (latitude +0.18°, longitude +0.0004°, altitude +9.0 km: the known sphere-vs-ellipsoid convention) |
| Security | Independent audit (`docs/security_audit.md`): 14 areas, 3 High findings fixed (request-size limit, crafted-token crash, PDF markup injection) | High fixed; Medium listed |
| Private-data boundary | A planted Space-Track-only row was visible only to the owner token, never to analysts or anonymous users | holds |
| Accuracy tool | `tools/accuracy/iss_vs_nasa.py` tested on synthetic data; the frame conversion matches precession theory | tool ready; **no real NASA comparison yet** |

## What has NOT been validated

- **The production stack as a whole.** The Docker rehearsal and `deploy/smoke_test.sh` are written but have
  never run: the laptop had too little free memory. This covers Caddy TLS and headers, rate limits through the
  proxy, backup and restore, and the scheduler staying quiet.
- **Accuracy against a precise orbit.** The NASA ISS file was not downloaded. The approval named a nasa.gov
  host; the file lives on an Amazon S3 host (`docs/accuracy_iss_report.md`).
- **The assistant's live LLM (Gemini) path.** Only the offline resolver was tested.
- **Visual-only test steps.** Colours and legends, the scrubber, keyboard shortcuts and the Cases tab still need
  a person (list printed by the QA runner).
- **Anything on Oracle Cloud.** No VM exists yet.

## Known limitations

- **LEO launch windows mostly come out CANNOT_SCREEN.** Thousands of objects cannot be bounded with public data:
  those manoeuvring or drag-affected, those with stale sets, and those whose radius would exceed 300 km. So
  "Cannot be CLEAR" is the common, honest answer.
- **Station-keeping constellations stay unresolved.** Starlink and similar manoeuvre often. Their approaches are
  listed as low confidence and never block or clear a time.
- **TLE accuracy is limited.** Public general-perturbations sets are good to roughly km-level near epoch and
  worse with age. That is not enough for conjunction assessment, which is why every result points operators to
  the 18th Space Defense Squadron.
- **The screening radius is a judgement.** radius-v3 = max(75 km, 2 × q99 + 8 km). The factor and margin are
  chosen, not derived from a validated error model.
- **The accuracy check covers one object.** Even once run, the ISS check is a sanity check on the radius model
  for a single, unusual object, not a calibration.
- **Alert monitors are inactive** on the current laptop database (migration 013 is not applied there). The app
  says so, rather than implying "no alerts = no risk".
- **Data is CelesTrak-only.** Space-Track data is owner-only and refused on the public deployment.

## Deployment readiness

| Item | Status |
|---|---|
| Application tests and frontend build | **pass** |
| Honesty lint | **pass** |
| TEST_GUIDE automated checks | **pass** (86/86) |
| TEST_GUIDE manual (visual) steps | not yet |
| Security audit, High findings | **pass** (fixed) |
| Security audit, Medium findings (login with an over-long password returns a server error; saved screens visible team-wide; public pages call outside services without caching; heavy public pages share the general rate limit; dependency updates) | not yet |
| Production configuration, Caddyfile, compose, deploy checker | **pass** (static checks) |
| Local production rehearsal + smoke test | not yet (needs about 6 GB free RAM) |
| Backup and restore drill | not yet (part of the rehearsal) |
| Seed database for the VM | **pass** (verified against its manifest) |
| Oracle VM, domain, TLS | not yet (owner) |
| ISS accuracy vs NASA | not yet (download approval) |
| Docs: DEPLOY_ORACLE, RUNBOOK, LAUNCH_CHECKLIST, scope / terms / privacy pages | **pass** |

## What the owner still has to do

1. **Oracle account and VM.** Create the Oracle Cloud account and an Always Free Ampere A1 VM (2 OCPU / 12 GB,
   Ubuntu 24.04 aarch64), following `docs/DEPLOY_ORACLE.md` steps 1–6. Afterwards set the instance metadata
   service to "Version 2 only" (security audit S-12).
2. **Domain.** Register or choose a domain and point an A record at the VM's reserved IP (DEPLOY_ORACLE step 7).
   Caddy then gets the TLS certificate automatically.
3. **age backup key.** Generate the age key pair on your own computer. Put only the public recipient (`age1…`) in
   the VM's env file. Keep the private key **off the VM**, in two safe places (RUNBOOK, backups).
4. **First analyst.** Create the first analyst account on the VM with `python -m backend.accounts create …`
   (password from stdin), then sign in once to check.
5. **Pay As You Go decision.** Decide whether to upgrade the Oracle account to Pay As You Go. It costs nothing at
   Always Free usage, but it protects an idle Always Free VM from reclamation and improves A1 capacity
   availability. It also means a card on file that could be charged if non-free resources are created.
6. **Before launch:**
   - free about 6 GB of RAM and run `deploy/rehearse.sh up` and `deploy/smoke_test.sh` (or ask Claude to);
   - approve the one NASA ephemeris download (exact URL in `docs/accuracy_iss_report.md`);
   - decide the Medium security findings, especially whether saved screens should be per user.
