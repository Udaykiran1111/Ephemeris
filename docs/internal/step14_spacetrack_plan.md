# Space-Track integration plan (revised 2026-11-26)

## Status

| What | State |
|---|---|
| Rules | From the owner-supplied User Agreement and API Use Guidelines (section 1). They **replace** the unverified secondary-source table in the first version of this plan (commit `9bbd320`). |
| Offline parts | **Built**: client, `redact()`, timing guard, merge counters, mocked-transport tests (section 2.5). |
| Private-data boundary | **Built** (Step 16): scope helper, lint test, per-scope caches, owner-only screens, export guard, Oracle refusal. Migration 010 written and scratch-tested, **not applied**. |
| Requests to space-track.org | One: the approved ISS dry run (login, one GP query, logout). |
| ISS dry run (section 2.6, step 2) | **Done** 2026-11-26 07:10 UTC, ledger 84–85, no element write (`docs/internal/step16_report.md`). |
| Scheduler | No Space-Track job is wired in yet. |

## 0. Credentials

| Check | Result |
|---|---|
| `backend/.env` git-ignored | Yes. `.gitignore:2 .env` matches it, and no `.env` file is tracked. |
| Credential values in the working tree or git history | **None found** (2026-11-26, rechecked after every doc change; only key names are printed). |
| Code that prints the environment or settings | None. |

Two findings in `backend/.env` are for the owner; I will not edit the file.

1. **Empty duplicate entries.**
   - Lines 20–21 hold empty `SPACETRACK_USERNAME` and `SPACETRACK_PASSWORD`.
   - The values are on lines 29–30, as `SPACETRACK_USER` and `SPACETRACK_PASSWORD`.
   - `EPHEMERIS_SCHEDULER_ENABLED` appears twice (lines 23 and 25).
2. **Variable names.** The legacy `ingestion/config.py` reads `SPACETRACK_USERNAME`. The new client reads only `SPACETRACK_USER` and `SPACETRACK_PASSWORD`, and fails closed (naming the missing key, never a value) if either is empty.

Built protections (`pipeline/spacetrack_client.py`, tested in `tests/pipeline/test_spacetrack.py`):

- **Where the credentials go.** Credentials are read from the environment only at login. They travel only in the POST form body to `/ajaxauth/login`, never in a URL, header, file or DB row.
- **Masking.** `Credentials.__repr__` and `__str__` print `***`.
- **`redact()`.** It replaces the raw, URL-encoded, form-encoded and JSON-escaped forms of both values before it truncates (300 characters). A value cut in half by truncation therefore cannot survive.
- **What passes through it.** Every message the client returns goes through `redact()`. That covers HTTP bodies, exception text from httpx, and login failures; for a login failure only the fixed text "login failed" is kept.
- **Logging.** A `RedactingFilter` is attached to the `httpx`, `httpcore` and `pipeline` loggers for the duration of a call.
- **Ledger.**
  - The login step is **not** a separate ledger row: `ingestion_runs.stage` only allows fetch, validate, normalize and snapshot.
  - The fetch row's `detail.calls` holds `[{"step": "login", "status": 200}, {"step": "query", ...}, {"step": "logout", ...}]`. It records statuses only, never bodies.
- **Tests (synthetic credentials).**
  - The cases: failed login, 401, 403 with a body echoing the username, 429, 500 with rate-limit text, 503 with a body echoing the password, a TLS error raised mid-query, a login exception, httpx's own INFO log lines, and the logging filter.
  - Each asserts that no form of either value appears.
- **Pre-commit scan.** It compares every `SPACETRACK_*` value from `.env` against the working tree and git history, printing key names only.

## 1. Rules (owner-supplied User Agreement and API Use Guidelines)

### 1.1 Transfer clause

The agreement forbids transferring:

> "any data or technical information… including the analysis of data… to any other entity without prior express approval"

(quoted as supplied by the owner; the elision is in the owner's quotation).

**Consequence for Ephemeris:** anything **derived** from Space-Track data is for the **account holder's own use only**. That covers:

- element sets;
- positions, the globe and the time scrubber;
- Plan screens and their verdicts;
- alerts;
- charts;
- reports, PDF and JSON exports;
- assistant answers.

It must be:
- **not public**: no anonymous page or API response;
- **not shown to other signed-in users**: analysts, viewers and every other account;
- **not in exported reports**: no PDF or JSON download, including the owner's own (an export is a file that leaves the system).

There is one more consequence. **External services are "another entity".** No Space-Track-derived value may be sent to an external API. That includes the LLM provider (Gemini), so the assistant never sees owner-only data (2.7).

### 1.2 Timing and frequency

| Rule | Enforcement (built) |
|---|---|
| GP queries only at **UTC minutes 10–20 or 40–50** | `check_timing()` refuses before any connection is opened |
| **At most once per hour** | `check_timing(now, last_gp_query_at)`. The last attempt comes from the ledger (any outcome counts once a connection was attempted). |
| Documented full-catalogue query | `GP_FULL_PATH = /basicspacedata/query/class/gp/decay_date/null-val/epoch/%3Enow-10/format/json` |

The guard applies to **every** GP query, including the one-object ISS test.

### 1.3 Conjunction-assessment warning

The agreement warns that public TLEs must not be used for conjunction assessment, and that operators should contact the 18th Space Defense Squadron (18 SDS). Ephemeris screens with public element sets, so it must carry this warning (section 4).

## 2. Design

### 2.1 Private-data boundary

**Principle.** Every read of element data names a **data scope**:

| Scope | Who | What it reads |
|---|---|---|
| `shared` | default; everyone, including the public | Element sets that are not Space-Track-only |
| `owner` | only the single account named in `EPHEMERIS_OWNER_USER_ID` | Everything |

The scope is resolved once per request from the authenticated user. It is never taken from a query parameter. If it is missing or unknown, it is `shared` (fail-safe).

**Database (migration 010, to be written and shown before any live apply).**

- **Views.**
  - `tle_history_shared`: `tle_history_usable` where `source <> 'space-track' OR celestrak_confirmed_at IS NOT NULL`.
  - `tle_history_owner`: equal to `tle_history_usable`.
- **New column.** `tle_history.celestrak_confirmed_at timestamptz NULL`, needed because of `UNIQUE (entity_id, epoch)`:
  - If a Space-Track row is stored first and CelesTrak later delivers the *same* element set, CelesTrak's insert is skipped by `ON CONFLICT`.
  - The CelesTrak writer then sets `celestrak_confirmed_at` on that row. This is the only update it may make: one nullable timestamp, never the elements or `source`.
  - The set was then independently obtained from CelesTrak and is shareable.
- **Plan screens.** New columns:
  - `data_scope text NOT NULL DEFAULT 'shared'` (`shared` / `owner`);
  - `element_sources jsonb`, for example `{"celestrak": 19480, "space-track": 812}`.

  A screen that read even one Space-Track-only set is `owner`.

**Every API path.**

- **One helper** owns the view name: `backend/data_scope.py: elements_view(scope) -> "tle_history_shared" | "tle_history_owner"`. All SQL that reads element sets takes the view name from it.
  - Today that is 15 backend files; `db_health_check` and `maneuver_provenance` read `tle_history` directly.
  - Admin and health tools that only count rows may keep reading `tle_history`, but print counts by source, never values.
- **Lint test.** It fails if any backend SQL string names `tle_history` or `tle_history_usable` outside an allow-list (the helper, the pipeline writers, the count-only tools).
- **Positions caches** (warm cache, compact positions, time scrubber) are keyed by scope, so an owner-scope result is never served to a shared request.
- **Responses that include owner-scope data** carry `"data_scope": "owner"` and the header `Cache-Control: private, no-store`.

**Per area.**

| Area | Rule |
|---|---|
| Public pages (landing globe, `/public/*`, `/entities/positions/compact` unauthenticated) | Always `shared` |
| Signed-in non-owner users | Always `shared` |
| Owner | `owner`. The UI shows a persistent "Includes Space-Track data: owner only" badge wherever owner-scope data is displayed. |
| Plan screens | A screen run in owner scope that used Space-Track sets is stored with `data_scope='owner'`. It is listed and opened only for the owner; it returns 404 to everyone else, not 403, so its existence is not disclosed. PDF/JSON export of an owner screen is refused, with the message "This screen used Space-Track data and cannot be exported (User Agreement)". Re-running it in shared scope is offered instead. |
| Alerts (conjunction job, when ever enabled) | Computed from `shared` only, because alerts are visible to every analyst. Space-Track data never creates an alert. |
| Assistant | Tools always use `shared`, including for the owner, because the answer path calls an external LLM (1.1). |
| Reports, case reports, charts | `shared` only. Charts in the owner's own UI may use `owner` scope, with the badge, and are not exportable. |
| Logs, ledger, `/ingestion/status` | Counts and statuses only; no element values |

**Oracle rule (the deployed system).**

- The deployed database (Oracle Cloud) and every dump made for or from it must contain **no `source='space-track'` rows**, and no `data_scope='owner'` screens.
- `SPACETRACK_ENABLED=false` there. Space-Track ingestion runs only on the owner's machine.
- **Enforced by:**
  - **A startup check.** If `EPHEMERIS_DEPLOYMENT=public` (set on Oracle), the API refuses to start when `SPACETRACK_ENABLED` is true, when `SPACETRACK_USER` is set, or when `SELECT count(*) FROM tle_history WHERE source='space-track'` or the owner-screen count is above 0. It exits with a one-line reason.
  - **A deploy check, `tools/check_private_data.py`.** Run against a dump before it is restored to the deployment, it refuses if any `space-track` row or owner screen is present.
- **The laptop DB's dumps** in `D:\Downloads\backups\` will contain Space-Track rows once ingestion starts. They are therefore **private** and must never be restored to the deployment. The deployment builds its own data from CelesTrak.
- If a laptop dump is ever needed for deployment, it is made from a scratch copy. Removing rows from that copy needs a separate owner decision, because the standing rule says database rows are never deleted.

### 2.2 Scheduler fit

- **The job.** A new job, `Job("spacetrack-gp", "spacetrack", every=12 h)`. It is not wired in yet.
  - One tick still runs at most one job.
  - A Space-Track tick is login, **one** GP query, then logout: one data request.
- **Time guards.**
  - The timing guard (1.2) applies on top of the 2-hour `MIN_GAP` and the job interval.
  - If a tick falls outside a window, the job is skipped as `refused`. Nothing is sent, and nothing counts as an attempt.
- **Halt rules.**

  | Outcome | Action |
  |---|---|
  | Login failure, 401, 403, 429, or rate-limit text in any body | **Halt.** Never retried, so a bad password cannot lock the account. |
  | 5xx, network or TLS error | End the tick, no halt |
  | Missing credentials | Halt |

  There is no retry inside a tick and no cache fallback.
- **Kill switches.**
  - `EPHEMERIS_SCHEDULER_ENABLED` and `ingestion_scheduler.enabled`, both existing.
  - `SPACETRACK_ENABLED`, which must be exactly `true` (built). While it is not, the job returns `disabled` and opens no connection.
- **Task timing proposal (not applied).**
  - `\Ephemeris\IngestionTick` fires today at :00 and :30 local time (IST). Those are UTC :30 and :00, which are outside both windows.
  - Proposed: fire at **IST :17 and :47**, which is **UTC :47 and :17**, inside 40–50 and 10–20.
  - CelesTrak jobs simply shift by 17 minutes; nothing else changes.
  - Exact command, run in an elevated or owner `cmd`; it changes only the start minute and keeps the 30-minute repetition:

    ```
    schtasks /Change /TN "\Ephemeris\IngestionTick" /ST 23:47
    ```

  - If `schtasks` asks for the account password (it can for S4U tasks), use the PowerShell equivalent, which keeps the principal:

    ```
    powershell -NoProfile -Command "$t = New-ScheduledTaskTrigger -Once -At ([datetime]::Today.AddHours(23).AddMinutes(47)) -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration ([TimeSpan]::FromDays(3650)); Set-ScheduledTask -TaskPath '\Ephemeris\' -TaskName 'IngestionTick' -Trigger $t"
    ```

  - Check afterwards with `schtasks /Query /TN "\Ephemeris\IngestionTick" /V /FO LIST`: Next Run Time should end in :17 or :47.
  - `tools/scheduler/install_task.ps1` would get the same change, so a re-install keeps the offset.

### 2.3 Query: `epoch>now-10` instead of `epoch>now-30`

The documented query returns current, not-decayed objects whose newest GP epoch is within 10 days.

Effect, measured on our own data today for the 19,648 in-orbit objects that have a usable set:

| Newest epoch | Objects | What the change means |
|---|---:|---|
| ≤ 10 d | 19,480 | returned by both queries |
| 10–14 d | 64 | **not refreshed** by the Space-Track pull, but still screenable under our 14-day rule using the set we already hold |
| 14–30 d | 44 | would have come back with `now-30`, but are beyond our 14-day rule anyway |
| > 30 d | 58 | not returned by either query |

So the change costs essentially nothing for screening. It makes the response smaller and stops stale or lost objects being re-delivered.

### 2.4 Merge with CelesTrak (built: `pipeline/spacetrack_gp.py`)

The five rules:

1. **Newest epoch wins.** No code is needed; "latest" is the newest-epoch row in the scope's view.
2. **Same object and epoch already stored.** Keep the existing row and count `duplicate_same_epoch`. If the mean elements differ beyond rounding (tolerances in `TOLERANCE`, with angles compared modulo 360°), also count `same_epoch_mismatch`, with 5 examples. It is never resolved automatically.
3. **New epoch for a known, not-decayed object.** Insert with `source='space-track'` and `ON CONFLICT DO NOTHING`. A conflict that appears concurrently is recounted as a duplicate.
4. **NORAD id not in `entities`.** Nothing is created. Count `not_in_entities`, with a sample of 20 ids.
5. **Marked decayed in `entities`.** Skipped; count `decayed_in_entities`.

Validation is the existing `validate_records` (it rejects, never repairs).

The writer's SQL contains no UPDATE, no DELETE and no `INTO entities`; a test enforces this.

### 2.5 Built in this step (offline only)

| File | What |
|---|---|
| `pipeline/spacetrack_client.py` | Credentials, `redact`, `RedactingFilter`, `enabled`, `check_timing`, `fetch_gp` (login, one GET, logout; outcome classes), `gp_single_path` |
| `pipeline/spacetrack_gp.py` | `plan_merge` (pure), `elements_differ`, `load_merge_inputs`, `write_merge` |
| `tests/pipeline/test_spacetrack.py` | 20 tests on `httpx.MockTransport`. No network, no DB. |

**Not built, waiting for review:**
- the scheduler job;
- `pipeline/run.py --spacetrack-gp`;
- migration 010;
- the scope helper and lint test;
- the startup and deploy checks;
- the UI badge and the warning text.

### 2.6 Test sequence (each step needs approval)

1. **Offline tests.** Done.
2. **ISS dry run.** Approved for later. Login, then `class/gp/NORAD_CAT_ID/25544/format/json`, then logout, inside a UTC window. It is recorded in `ingestion_runs` (`source='space-track'`), with no `tle_history` write. Afterwards: check the parse, compare the epoch with our CelesTrak ISS set, and scan logs and ledger for the credential values. This needs the `run.py` entry point built first.
3. **Same query, writing.** One row or one duplicate. This needs migration 010 and the scope helper live first, so the row is private from the moment it exists.
4. **One full pull, run by hand** in a window. Report the counts before enabling the job.
5. **`SPACETRACK_ENABLED=true` for the scheduler**, after review.

### 2.7 What does not change

- Alerts are never touched by ingestion.
- Legacy loaders are never used.
- The 14-day rule and the validation rules are unchanged.
- `audit_log` is untouched.
- `ENABLE_BACKGROUND_JOBS=false` stays for tests and the API.

## 3. What changes in the numbers

Baseline today (live, read-only):

| Measure | Now |
|---|---:|
| Entities | 71,294 |
| In orbit with a usable set | 19,648 |
| … of which ≤ 3 d ("current") | 18,483 |
| … of which ≤ 14 d (screenable) | 19,532 |
| In orbit with **no** element set | **15,821** |

After one full pull (estimate; it will be measured at step 2.6/4):

| Who / what | Change |
|---|---|
| Public and other users | **No change.** They stay on `shared`. |
| Owner | Usable in-orbit objects rise towards the GP count, about 28,000–33,000 (estimate). |
| Owner: Global tab | More points, with the "Includes Space-Track data: owner only" badge. Positions payload and compute roughly double for the owner scope; `docs/internal/perf_budget.md` to be rechecked for that scope. |
| Owner: Plan screening | More objects screened, so verdicts may change. Those screens are owner-only and cannot be exported. |
| Owner: "Not screened" line | Falls from 15,821 to the residual: classified, lost, NEA/NIE, not Earth orbit, most NORAD > 99,999. |
| Shared screens and alerts | Unchanged, because they never use Space-Track-only sets. |

## 4. Conjunction-assessment warning: proposed wording and placement

**Wording:**

> **Not for conjunction assessment.** Ephemeris screens against public general-perturbations element sets (TLE/OMM). Their accuracy is not sufficient for conjunction assessment or collision-avoidance decisions. Spacecraft operators should contact the 18th Space Defense Squadron (18 SDS) through Space-Track.org for conjunction assessment. Not for safety-of-life use.

**Placement:**

| Where | How |
|---|---|
| Plan tab | A fixed notice at the top of the Plan tab, above the trajectory input. It is not dismissible, and is in body text, not small print. |
| Every screen result | Repeated directly above the verdict, so a screenshot of the result carries it. |
| Saved screens | At the top of the saved-screen view. Stored with the screen as `warning_text`, so old screens keep the wording they were shown with. |
| PDF report | First page under the title, and a one-line footer on every page: "Not for conjunction assessment; operators contact 18 SDS." |
| JSON export | A top-level `"warning"` field |
| Alert pills (backlog) | Keep the wording "inside screening radius", never a probability (already in `PLAN_AND_STATE` § 7) |

## 5. Other Space-Track data (not building)

The transfer clause (1.1) applies to every class. Anything below would be **owner-only**, under the same boundary.

| Class | Possible use | Constraint |
|---|---|---|
| `cdm_public` | Published conjunctions, shown next to our screening | Owner-only; never alerts or exports |
| `tip` | Re-entry windows | Owner-only |
| `decay` | Faster decay dates | Owner-only. Would need a rule change: decay comes from SATCAT. Shared decay must stay CelesTrak SATCAT. |
| `satcat` | Cross-check against CelesTrak SATCAT | Owner-only; entities stay CelesTrak-sourced |
| `gp_history` / bulk files | Fill history gaps; breakup replay | Owner-only |
| `boxscore`, `launch_site` | Reference tables | Owner-only |

## 6. CelesTrak groups for the debris and rocket bodies we don't fetch (plan only)

One owner-approved page request, `https://celestrak.org/NORAD/elements/`:

| Field | Value |
|---|---|
| Time | 2026-11-26 06:34 UTC |
| Result | HTTP 200, 25,302 bytes |
| sha256 | `7c2a2ece…` |
| Ledger | `ingestion_runs` id 83, `feed_group='reference:group-list'` |
| Raw page | Saved to `data/raw/celestrak/group_list_20261126T063405Z.html` (git-ignored) |

**What the page lists.**

- **Debris groups.** Only three: Fengyun 1C, Iridium 33 and Cosmos 2251. **All three are already fetched.**
  - The Cosmos 1408 debris group is no longer listed.
  - There is **no rocket-body group** and no general debris group.
- **All groups:** 49 distinct GROUP/SPECIAL links. The others are payload-oriented:
  - stations, active, analyst, last-30-days;
  - constellations: Starlink, OneWeb, Qianfan, Kuiper, …;
  - GNSS, weather, science and similar;
  - plus "100 brightest" (`visual`) and the GEO Protected Zone queries (`SPECIAL=gpz`, `gpz-plus`).
- **Notice on the page:** CelesTrak ran out of 5-digit catalogue numbers on 2026-07-11, and the official SATCAT is at 101,513. New objects get 6-digit numbers, so GP data for them is available only in OMM/JSON/CSV, not TLE. We already use OMM JSON.

**The 14,854 objects "outside our feeds"** (live, read-only):

| Measure | Count |
|---|---:|
| debris | 9,545 |
| payload | 2,937 |
| rocket body | 2,330 |
| unknown | 42 |
| Still without any element set today | 14,853 |
| Owner: CIS | 5,640 |
| Owner: US | 5,054 |
| Owner: PRC | 2,522 |
| Owner: FR | 575 |

**What the listed groups could cover:**

| Group | Could cover | Count |
|---|---|---:|
| Debris groups | **Nothing new.** We fetch all three. 347 of the 14,854 belong to those launches but are not in the groups: 318 from 1999-025 (e.g. CZ-4B DEB), 21 from 1993-036, 8 from 1997-051. | 0 |
| `visual` ("100 (or so) brightest") | Some bright rocket bodies. Small; membership unknown without fetching. | small |
| `gpz` / `gpz-plus` | Objects in or near the GEO protected zone, including dead payloads and rocket bodies. Membership unknown without fetching; GEO is a small share of the 14,854. | small |
| `last-30-days`, `analyst` | Not relevant: new launches are already in `active`, and analyst objects have no SATCAT entity. | 0 |

**Conclusion.** No CelesTrak group covers the bulk. The objects are old debris and rocket bodies spread over hundreds of launches. The largest clusters:

| Launch | Example object | Objects |
|---|---|---:|
| 2022-151 | CZ-6A DEB | 611 |
| 2024-140 | CZ-6A DEB | 574 |
| 1981-053 | COSMOS 1275 | 401 |
| 2000-055 | NOAA 16 | 354 |
| 1999-025 | — | 318 |
| 1970-025 | NIMBUS 4 | 265 |
| … | … | … |

The top 15 launches hold 4,225 objects. Two routes for the rest:

- **Space-Track's full GP pull** (owner-only data, section 2). This covers nearly all of them for the owner.
- **CelesTrak per-launch queries** (`gp.php?INTDES=yyyy-nnn`). This is shareable data, but it would be one request per launch: 15 requests for the top 4,225, many more for the long tail. It needs its own approval, and a check against CelesTrak's usage policy.

The precise "has public elements" count per object still needs the SATCAT status columns (Step 14 item 1).
