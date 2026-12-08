# Ephemeris: where things stand (2026-12-08)

Written for the owner, in plain language. Details are in the linked documents.

## What changed since 2026-12-06

**2026-12-08, session S5 (phase 1 of 5):**
- Open access without accounts (`AUTH_MODE=open`, default in production): each browser has a random cookie id
  that owns its saved Plan items, cases and alert acknowledge/close marks; nothing it does changes shared state
  for other visitors. Owner login only with `AUTH_MODE=login` (local). Anonymous abuse limits per IP, per
  browser and globally. Needs migration 015 on the VM (`deploy.migrate up`); not applied to the live laptop DB.
  Smoke test: `--open-access` (26/26 on scratch). Details: docs/security_audit.md "Open access re-run".

**2026-12-08, session S5 phases 2, 4, 5:**
- Developer page at `/developer` (footer and landing links): bio, three links, e-mail assembled in the browser,
  owner photo (480 px WebP, 9 KB), independence and not-safety-of-life line. No form, tracking or third-party script.
- Plan tab charts (SVG, no library): ground track with encounter markers, altitude/speed, encounter timeline,
  closest objects, unresolved reasons; V2 adds the liftoff x T+ heatmap. Tier hatches plus text, data tables as
  text alternatives, never green. API gained additive `track` and `heatmap` fields only.
- Logo: one original SVG mark (planet, orbit, tracked object) and an Inter 600 wordmark on every top bar, the
  developer page and an SVG favicon. The owner's `devloper/eplogo2.png` (reads "EPEMERIS", no font file or
  name found) was not used; no font is bundled beyond Inter (SIL OFL). Old PNG logos are kept but unused
  (`logo1.jpg` stays as the apple-touch icon).

**2026-12-08, session S5 phase 3 (real OEM support):**
- OEM files in EME2000 (J2000) are accepted and converted to TEME (checked to 1–2 m in LEO against the astropy
  ISS tool and a published example). Real files span days, so a screen covers one stated slice: by default the
  first 2 hours, at most 5 h 33 min, on a 10 s grid interpolated between file states with a stated error bound.
- The screened object excludes itself (and, for the ISS, its registry modules), with an "Excluded: …" line.
- Real NASA files: the ISS file validates (721 states, bound 0.29 km); on the scratch copy (catalogue
  2026-12-06) the ISS screens CLOSE_APPROACH with debris at 78–105 km; past-dated Artemis files fail freshness
  honestly (CANNOT_SCREEN). One "OEM" file is an HTML page and is now rejected as such. 28/28 derived variants
  behave as stated. Details: docs/real_oem_report.md.
- Open question for the owner: docked visiting vehicles still appear as low-confidence approaches at 0.1 km.

**2026-12-08, later (session S4):**
- The ISS errors were compared with the radius radius-v3 gives a 400–800 km payload of the same age. All age
  bins are covered, so no change to radius-v3 is proposed. Table under "Known limitations".
- Cutover notes were added to `docs/DEPLOY_ORACLE.md` ("Go-live order", free DuckDNS/sslip.io host name, seed
  rebuilt on deploy day, step 10a smoke test) and `docs/RUNBOOK.md` (10 the VM scheduler's first 24 h, 11 retire
  the laptop task `Ephemeris\IngestionTick`, 12 smoke test failed).

**2026-12-08 (session S3, the security, accuracy and smoke-test session):**

- **Security Medium findings fixed** (`docs/security_audit.md`, status table):
  - an over-long password now gets a plain 401, not a server error;
  - saved screens are **personal**, like sweeps: others get 404;
  - the APOD, news, weather and launch pages are served from a 15-minute server cache, with a switch
    (`ENABLE_PUBLIC_UPSTREAM=false`) that turns off every outside call;
  - heavy public pages have their own, much smaller per-IP limits;
  - dependencies are upgraded: only chromadb's 5 unfixable advisories remain; WeasyPrint is removed; npm audit
    reports 0;
  - DEPLOY_ORACLE has the "metadata service Version 2 only" steps.
- **ISS accuracy measured** against NASA's ephemeris (one approved download): results below and in
  `docs/accuracy_iss_report.md`.
- **The smoke test runs against any URL.** On the laptop it passed 22/22 against the real app in production mode
  on the scratch seed copy. While doing this, one defect was found and fixed: a second sweep for a busy user
  could slip through.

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
| Code behaviour | 741 offline unit and integration tests; frontend production build (Vite 8, react-router 7) | all pass |
| Honesty wording | Permanent lint (`tests/test_honesty_lint.py`) over API texts, the frontend source and build, and generated PDFs: never "safe", "cleared", "go/no-go", "window open" or a probability value | passes; one page sentence fixed |
| Manual test guide | `tools/qa/run_guide_checks.py` automates the API side of `docs/TEST_GUIDE.md` sections 1–5, 7, 8 and 9. Live data read-only; screens and sweeps on a scratch copy; no network | **86 pass, 0 fail**. One small defect found and fixed: a reopened screen's timestamps were formatted differently |
| UI views | Headless-browser screenshots on localhost only (`logs/screenshots/s2_*.png`): Constellations chip, Fresh / Stale filters, inspector with the data source, footer in both monitor states, V1 synthetic result with the 18 SDS warning, saved screen + Export, V2 sweep, `/scope` | captured; no external host contacted |
| ISS position | Ephemeris's live ISS position vs an independent WGS84 conversion of the same element set (`run_guide_checks` 9.x) | within the guide's tolerances (latitude +0.18°, longitude +0.0004°, altitude +9.0 km: the known sphere-vs-ellipsoid convention) |
| Security | Independent audit (`docs/security_audit.md`): 14 areas; 3 High and 6 Medium findings fixed, S-12 documented | High and Medium fixed (chromadb: no fix exists) |
| Private-data boundary | A planted Space-Track-only row was visible only to the owner token, never to analysts or anonymous users | holds |
| ISS vs NASA ephemeris | One public NASA/JSC file (2026-12-07 → 12-22), 1,801 comparisons, two CelesTrak element sets | error q99 ≤ 1.9 km up to 2 days, 3.6 km at 2–3 days, 31 km at 5–7 days, 162 km at 7–14 days; first error over 75 km at 9.9 days |
| Smoke test (no Docker) | `deploy/smoke_test.sh --base-url` against `backend.main` in production mode on the scratch seed copy, port 8020 | read-only 14/14; with safe writes and lockout 22/22; `deploy.check` PASS ×4 |

## What has NOT been validated

- **The production stack as a whole.** The Docker rehearsal has still not run: the laptop had 2.6 GB of free
  memory, below 4 GB. So the following are still unverified: Caddy TLS and headers, rate limits through the
  proxy, the containers (including the new image without WeasyPrint's libraries, on arm64), backup and restore,
  and the scheduler and monitors staying quiet. The app-level checks did pass without Docker (above). The rest
  is for the VM on deploy day (`deploy/rehearsal.md`, "Smoke test against any URL").
- **Accuracy for anything but the ISS.** The NASA comparison covers one object, one file and essentially one
  element set. Most of it compares two forecasts. It is a sanity check, not a calibration.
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
- **ISS errors vs the radius for 400–800 km payloads** (`docs/accuracy_iss_report.md`): every age bin is covered.

  | Age bin | ISS q99 | Payload radius (radius-v3) | Covered | Margin |
  |---|---|---|---|---|
  | 0–6 h | 1.45 km | 75 km | yes | 73.5 km |
  | 6 h–1 d | 1.73 km | 75 km | yes | 73.3 km |
  | 1–3 d | 3.45 km | 352 km (over the 300 km cap: unresolved) | yes (no radius applied) | — |
  | 3–7 d | 31.2 km | 1,691 km (unresolved) | yes (no radius applied) | — |
  | 7–14 d | 162.4 km | 5,940 km (unresolved) | yes (no radius applied) | — |

  A payload at that height is screened with a radius only up to 1 day old, and there the radius is the 75 km floor
  against an ISS error under 2 km. One caution: at 0–6 h the ISS's q99 (1.45 km) is slightly above the table's
  own payload q99 (1.37 km). The floor covers it 50 times over.
- **The accuracy check covers one object.** radius-v3 gives the ISS no radius at all (crewed stations are
  unresolved). Its own errors would stay inside the 75 km floor up to 7 days but **exceed it from about 9.9
  days** (q99 162 km at 7–14 days). For ordinary LEO payloads the table radius is already over the 300 km cap
  after 1 day, so those are unresolved anyway.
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
| Security audit, Medium findings | **pass** (fixed; chromadb advisories have no fix) |
| Production configuration, Caddyfile, compose, deploy checker | **pass** (static checks) |
| Smoke test, app level (no Docker, scratch copy) | **pass** (22/22) |
| Local Docker rehearsal | not yet (2.6 GB free RAM; replaced by the smoke test on the VM) |
| Backup and restore drill | not yet (part of the rehearsal) |
| Seed database for the VM | **pass** (verified against its manifest) |
| Oracle VM, domain, TLS | not yet (owner) |
| ISS accuracy vs NASA | **done** (one object; see limitations) |
| Docs: DEPLOY_ORACLE, RUNBOOK, LAUNCH_CHECKLIST, scope / terms / privacy pages | **pass** |

## What the owner still has to do

00. **Logo and font.** If you want your own lettering, send the font name and its licence (OFL or similar can
   be self-hosted) or an SVG of the corrected wordmark; `devloper/eplogo2.png` spells "EPEMERIS".

0. **Open access decision.** The public build now defaults to open access (no accounts). To keep invitation-only
   accounts instead, set `AUTH_MODE=login` in `deploy/.env.production` and build with `VITE_AUTH_MODE=login`.

1. **Oracle account and VM.** Create the Oracle Cloud account and an Always Free Ampere A1 VM (2 OCPU / 12 GB,
   Ubuntu 24.04 aarch64), following `docs/DEPLOY_ORACLE.md` steps 1–6, including "Instance metadata service:
   Version 2 only" in step 3.
2. **Domain or free host name.** Either point a domain's A record at the VM's reserved IP, or, for the first
   deployment, use a free DuckDNS or sslip.io name (DEPLOY_ORACLE step 5, "No domain yet"). Caddy gets the
   TLS certificate automatically either way.
3. **age backup key.** Generate the age key pair on your own computer. Put only the public recipient (`age1…`) in
   the VM's env file. Keep the private key **off the VM**, in two safe places (RUNBOOK, backups).
4. **First analyst.** Create the first analyst account on the VM with `python -m backend.accounts create …`
   (password from stdin), then sign in once to check.
5. **Pay As You Go decision.** Decide whether to upgrade the Oracle account to Pay As You Go. It costs nothing at
   Always Free usage, but it protects an idle Always Free VM from reclamation and improves A1 capacity
   availability. It also means a card on file that could be charged if non-free resources are created.
6. **Go live in the documented order** (DEPLOY_ORACLE "Go-live order"):
   - rebuild and verify the seed that day;
   - deploy;
   - smoke test with `--base-url` (temporary `smoke` account, then disable it);
   - first analyst;
   - scheduler on, then disable the laptop task `Ephemeris\IngestionTick` after the VM's first good fetch;
   - monitors, then announce.
7. **Before launch:**
   - run `deploy/smoke_test.sh --base-url https://<domain>` from the laptop (then with `--allow-writes --user
     <analyst>`), `deploy.check` and the restore drill on the VM (`deploy/rehearsal.md`); or free about 6 GB of
     RAM for the local Docker rehearsal;
   - decide `ENABLE_PUBLIC_UPSTREAM` (default on, cached; off hides the landing picture and news);
   - after the rehearsal or the VM checks pass, approve dropping the scratch databases (`ephemeris_scratch_mig`,
     `_mig2`, `ephemeris_seed_verify`) and deleting `deploy/.rehearsal/` (kept until then).
