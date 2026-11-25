# Space-Track integration: plan only (2026-11-26)

Status: **PLAN, NOT APPROVED.** This document involved no code, no request to space-track.org and no login.

Nothing in it may be built or run until the owner approves:
- reading the official rules (section 1);
- the tiny test query (section 2.6).

## 0. Credentials: checks done today (read-only)

| Check | Result |
|---|---|
| `backend/.env` git-ignored | Yes. `.gitignore:2 .env` matches it, and no `.env` file is tracked. |
| Credential values anywhere in the working tree (logs/, docs/, data/, frontend/, backend/, archive/, design_ref/) | **None found.** The scan compared values in memory and printed only key names. |
| Credential values anywhere in git history (`git log --all -p`) | **None found.** |
| Code that prints or logs the environment or settings | None. The only env print is the sentence-transformers cache path in `backend/rag.py:167`. |

Two findings in `backend/.env` need the owner. I will not edit that file myself.

1. **Duplicate, empty entries.**
   - Line 20 `SPACETRACK_USERNAME=` and line 21 `SPACETRACK_PASSWORD=` are empty.
   - The real values are on line 29 `SPACETRACK_USER=` and line 30 `SPACETRACK_PASSWORD=`.
   - Python-dotenv takes the last `SPACETRACK_PASSWORD`, so it works today, but this is fragile.
   - `EPHEMERIS_SCHEDULER_ENABLED` also appears twice (lines 23 and 25).
   - Suggested: delete lines 20–21 and one of 23/25.
2. **Name mismatch.** The existing `ingestion/config.py` reads `SPACETRACK_USERNAME`, which is empty. The new client will read `SPACETRACK_USER` and fail closed if either value is missing. It will never fall back to another name silently.

How the credentials will be kept out of logs and reports (built and tested with the client, before any live request):

- **Sending.** Credentials are read from the environment only when logging in. They go only in the POST form body to `/ajaxauth/login`, never in a URL, a query string, an argument, a file or the database.
- **Ledger.**
  - `ingestion_runs.request_url` stores the data-query URL, which contains no credentials.
  - The login step is recorded as stage `login`, with no URL body and no response body. Only its HTTP status and a fixed message are stored ("login ok" / "login failed").
- **Error text.** Any exception or response text that could reach a log, the ledger, a report or the UI is passed through one `redact()` function. It replaces both values with `***`, and the text is then cut to 300 characters.
- **Logging.** httpx's INFO request log prints method and URL only, never form bodies. A logging filter on the `httpx` and `pipeline` loggers applies `redact()` anyway.
- **Tests (offline, mocked transport)** cover a failed login, a 401, a 500 with a body that echoes the username, and an exception raised mid-request. Each asserts that neither value appears in any of:
  - captured logs (`assertLogs`);
  - ledger rows;
  - the tick's JSON result;
  - the `/ingestion/status` response.
- **Pre-commit secret scan.** The scan run before each commit is extended to both Space-Track values, by key name, printing names only.

## 1. Space-Track rules

### 1.1 What I could and could not read

I did **not** read the user agreement or the API Use Guidelines on space-track.org:

- Fetching those pages is a request to Space-Track, and you asked for approval first.
- The user agreement is shown at registration and login, and the API guidelines page (`/documentation`) renders with JavaScript. An unauthenticated fetch may therefore not return the text in any case.

What is below comes from secondary sources: client-library documentation and third-party mirrors found by web search, plus my own prior knowledge. **None of it is a quote from space-track.org.** It has to be confirmed before any request.

One of the following is needed:

- **(a)** You paste the current User Agreement and the "API Use Guidelines" section of `https://www.space-track.org/documentation`, as shown when logged in. This is preferred: it needs no automated request.
- **(b)** You approve one unauthenticated GET of `https://www.space-track.org/documentation`, with no login, an honest User-Agent and no retry.

### 1.2 Rules as reported by secondary sources (UNVERIFIED)

| Topic | What secondary sources say | Source | Confidence |
|---|---|---|---|
| API rate limit | "less than 30 requests per 1 minute(s) / 300 requests per 1 hour(s)". Older versions said 20/min; a library changelog records the increase to 30 "as documented by Space-Track". | spacetrack (Python) library docs | Medium. Consistent across two libraries. |
| Exceeding limits | "results in temporary account suspension" | brahe library docs | Medium |
| Per-class download frequency | Libraries note that their throttling "cannot help you with the other limits outlined in the API Use Guidelines such as how often you download certain data". The specific figures were not found. | spacetrack library docs | **The existence of per-class limits is confirmed; the figures are unknown.** |
| Full GP catalogue | My recollection, not verified: the guidelines recommend one query for the whole current catalogue (`class/gp`, `decay_date/null-val`, `epoch/>now-30`), **no more than once per hour**, instead of many per-object queries. | prior knowledge | Low until read |
| Query timing | My recollection, not verified: scheduled scripts should **avoid the top and bottom of the hour** (:00 and :30). | prior knowledge | Low until read. **Affects us**: our task fires at :00 and :30. |
| SATCAT class | My recollection, not verified: updated about once a day; query at most once a day. | prior knowledge | Low |
| GP history | My recollection, not verified: bulk history is to be taken from the published bulk files, not by repeated `gp_history` API queries. | prior knowledge | Low |
| Deprecated classes | `tle`, `tle_latest`, `tle_publish` and `omm` are deprecated in favour of `gp` / `gp_history`. | spacetrack changelog; MCP project | Medium |
| Login/session | Login is a POST to `/ajaxauth/login` and returns a session cookie, which is used for queries; logout is `/ajaxauth/logout`. Specs mirrored on apis.io describe cookie-session security. | apis.io mirrored specs; library docs | Medium. Session lifetime unknown. |
| Account sharing | Accounts are individual. Credentials must not be shared, and automated use is under the account holder's responsibility. | prior knowledge | Low until read |
| Redistribution | Secondary sources say the agreement **limits redistribution of the data to third parties**. A 2026 glossary describes it as "a US-government data-use agreement that limits redistribution of the raw catalogue". A library's documentation says users must abide by restrictions that include "not making the data available to a third party". Historically (2005 reporting), redistribution needed DoD approval. Some organisations redistribute under separate agreements: CelesTrak, and SatNOGS under a US Space Command agreement. | orbitalradar.com glossary; Astro::SpaceTrack docs; Spaceflight Now 2005; Libre Space forum | **Medium, and the most important item** |

### 1.3 What affects a public deployment of Ephemeris (flags)

1. **Redistribution: blocking until read.**
   - If the agreement forbids passing Space-Track data to third parties without approval, a public Ephemeris must not serve Space-Track element sets, or anything that lets a visitor reconstruct them.
   - Today these endpoints are **unauthenticated** and return element data:
     - `/entities/{id}/orbit_details` returns mean motion, eccentricity, inclination, B\*, the drift rate, and line1/line2/OMM read at `entities.py:909`;
     - `/entities/{id}/history` returns epoch, inclination, eccentricity, apogee/perigee and mean motion per element set;
     - `/entities/positions/compact` returns derived positions.
   - Proposed default until the terms are read:
     - Space-Track element sets are used **internally only**: screening, and positions for signed-in users.
     - Every public response keeps using CelesTrak sets only. This is a per-request filter on `tle_history.source`.
     - A public visitor sees the same numbers as today.
2. **Derived products.** Whether positions, conjunction results and screen reports computed from Space-Track data may be shown publicly is a separate question. It needs the agreement's exact wording. Until then, treat derived products as restricted the same way.
3. **Timing.** If the "avoid :00/:30" rule is real, Space-Track jobs must start at an offset minute (for example :17 and :47). That needs a second Windows trigger or an in-tick delay. The CelesTrak jobs are unaffected.
4. **One account, one machine.** The credentials belong to one registered user. A public deployment running from a server would make that server act under the owner's account. Check whether the agreement allows that or requires an organisational account.
5. **Attribution.** CelesTrak attribution already appears in the data-sources text. Space-Track data would add its own attribution line wherever it is shown. Wording to follow the agreement.

## 2. Fetch design (follows section 1 once verified)

### 2.1 One request per tick, same scheduler

- A new job, `Job("spacetrack-gp", "spacetrack", every=<interval>)`, in `pipeline/scheduler.py`.
- One tick still runs **at most one job**, as today (`ready[0]`). A Space-Track tick makes:
  1. `POST /ajaxauth/login`;
  2. **one** data query: `GET /basicspacedata/query/class/gp/decay_date/null-val/epoch/%3Enow-30/orderby/norad_cat_id/format/json`;
  3. `GET /ajaxauth/logout`.

  That is three HTTP calls for one data request, far under 30/min and 300/h. **Approval point:** you asked for one request per tick; the login and logout are unavoidable extras, and I'd count them as part of that one request.
- Interval: the published full-catalogue minimum, if any, or **12 h**, whichever is longer.
- The failure rules are the same as CelesTrak's, plus a stricter rule for login:

  | Response | Action |
  |---|---|
  | 5xx | ends the tick, no halt |
  | 403 or 429 | **halts** the scheduler (`halted_reason`) |
  | 401 or a failed login | **halts** at once and never retries (repeated failed logins risk locking the account) |
  | any other error | ends the tick |

  There is no retry inside a tick and no silent fallback to cached data.
- Guards:
  - the 2-hour `MIN_GAP` applies after any incomplete attempt;
  - stuck-run recovery applies unchanged.
- Kill switches:
  - `EPHEMERIS_SCHEDULER_ENABLED` and `ingestion_scheduler.enabled`, both existing;
  - a new **`SPACETRACK_ENABLED`** (default false). While it is false the job is reported as `disabled` and makes no request.
- User-Agent: `Ephemeris/<version> (ingestion; Space-Track account holder)`. It contains no personal details.
- The full response (~30–40 MB of JSON, an estimate) is held in memory only. It is never written to `logs/`.
- Optionally the raw file is kept under `data/raw/spacetrack/`, which is git-ignored, with its sha256 recorded, the same as the SATCAT `--keep-raw`. This is **only if the agreement allows keeping copies**; default off.

### 2.2 Ledger

- `ingestion_runs.source = 'space-track'`, which the existing check constraint already allows.
- Stages:
  - `login`: status only;
  - `fetch`: URL, HTTP status, bytes, sha256;
  - `validate`: received, valid and rejected, with a rejected sample of NORAD ids and reasons only;
  - `normalize`: rows inserted, duplicates, and the merge counts in 2.3.

### 2.3 Merge with CelesTrak

- Both sources publish the same 18 SDS general-perturbations element sets, so most incoming sets will be **identical** (same object, same epoch) to sets we already hold from CelesTrak.
- `tle_history` has `UNIQUE (entity_id, epoch)`, and `source` already allows `'space-track'`.
- Rules:
  1. **Newest epoch wins.** The usable "latest" for an object is the newest-epoch set in `tle_history_usable`, whichever source it came from. This needs no change.
  2. **Same object, same epoch:** keep the existing row with `ON CONFLICT DO NOTHING`. The row is never overwritten and never deleted. Count it as `duplicate_same_epoch`.
     - Compare the mean elements with the stored ones. A difference beyond rounding is counted as `same_epoch_mismatch`, with five examples in the ledger detail. This is a data-quality signal and is never resolved automatically.
  3. **A new epoch for a known object:** insert it with `source = 'space-track'`. The existing validation and quarantine rules apply unchanged.
  4. **An object not in `entities`:** do **not** create an entity from GP data. Count it as `not_in_entities`, with up to 20 NORAD ids in the detail. Entities still come only from SATCAT.
  5. **An object we have marked decayed:** skip it and count it as `decayed_in_entities`. Decay status is never changed from GP data.
- Each element set's source stays recorded per row (`tle_history.source`). The public-response filter in 1.3 depends on that column.
- Existing indexes are expected to suffice; to be checked with `EXPLAIN` on a scratch copy.
- **No migration is expected** for the core merge. If one turns out to be needed (for example a `source` index), it follows the usual sequence: dry run, scratch DB, pg_dump, then you see the SQL before live.

### 2.4 What does not change

- Alerts are never touched by ingestion.
- Legacy loaders are never used.
- The 14-day screening rule and all validation rules are unchanged.
- `audit_log` is untouched.
- `ENABLE_BACKGROUND_JOBS=false` stays as it is for tests and API runs.

### 2.5 Code layout (to build after approval)

- `pipeline/spacetrack_client.py`: login, a single query and logout, plus `redact()`. No retries. It takes an injected `httpx` transport so tests never reach the network.
- `pipeline/spacetrack_gp.py`: validate and normalise through the existing `backend/elements.py` OMM path, plus the merge counters.
- `pipeline/run.py --spacetrack-gp [--dry-run] [--norad 25544]`.
- Tests: the credential-leak tests (section 0), merge rules 1–5, halt on 401/403/429, end the tick on 5xx, and `SPACETRACK_ENABLED=false` makes no request.

### 2.6 Testing with a tiny query first

Each stage needs your approval:

1. **Offline:** run all tests against a mocked transport.
2. **One tiny live query, dry run, no DB write:**
   - `python -m pipeline.run --spacetrack-gp --norad 25544 --dry-run`;
   - this is login + `class/gp/NORAD_CAT_ID/25544/format/json` + logout, recorded in `ingestion_runs`;
   - check that the response parses, that the epoch matches or is newer than our CelesTrak ISS set, and that the duplicate/mismatch logic classifies it correctly;
   - grep logs and ledger for the credential values (names only printed).
3. **Same query, writing.** At most one row is inserted, or one `duplicate_same_epoch` is counted.
4. **One full-catalogue pull, run by hand** at an offset minute. Report the counts (section 3) before the scheduler job is enabled.
5. **Scheduler:** enable `SPACETRACK_ENABLED=true` only after step 4 has been reviewed.

## 3. What changes in the numbers

Live baseline today (read-only query, 2026-11-26):

| Measure | Now |
|---|---:|
| Entities | 71,294 |
| In orbit (no decay date) with a usable element set | 19,648 |
| … of which epoch ≤ 3 d ("current", Global tab) | 18,483 |
| … of which epoch ≤ 14 d (screenable) | 19,532 |
| In orbit with **no** element set ("unscreened" line) | **15,821** |
| … NORAD > 99,999 | 201 |
| … "USA n" names | 682 (592 of them in the Step 13 USA bucket) |
| Element sets by source | celestrak 696,509 · space-track 0 |

Expected after one full GP pull. This is an estimate; the real count comes from step 2.6/4, or more precisely from the CelesTrak SATCAT gap report still pending from Step 14:

- **GP rows received:** roughly the public on-orbit catalogue, **about 28,000–33,000** (estimate; not checked).
- **In orbit with a usable element set:** rises from 19,648 towards the GP count. Most of the 14,854 "outside our feeds" objects (mainly debris and rocket bodies in groups we don't fetch) should gain one.
- **These will not gain elements:**
  - objects whose orbits are not published (the US "USA n" payloads);
  - lost objects (SATCAT NCE);
  - NEA/NIE objects;
  - objects not in Earth orbit;
  - most of the 201 above 99,999.

  These stay in the unscreened line.
- **Global tab:**
  - The "current" count and the globe point count rise by roughly the same amount.
  - The compact positions payload (113 KB gzip for 16,585 points today) would roughly double, and the positions computation and warm-up time with it. `docs/perf_budget.md` and `tests/test_landing_budget.py` need re-checking.
  - The public landing globe would stay on CelesTrak sets under the 1.3 default, so its numbers would **differ** from the signed-in Global tab. Both labels must say which data they use.
- **Plan screening:**
  - More objects are screened, so more conjunction candidates. Some verdicts that are CLEAR today could change.
  - Stored screens keep the counts recorded at the time. They are never recomputed silently.
- **"Not screened: N objects have no element set" line:**
  - It falls from 15,821 to the residual: classified, lost, NEA/NIE, not Earth orbit, and the 5-digit-limit cases. My estimate is in the low thousands; it will be measured, not assumed.
  - The sentence stays, and gains a breakdown by reason once the SATCAT status columns (migration 009) are live.
- **Alerts:** no change. Ingestion never touches alerts. The conjunction job is off (`ENABLE_BACKGROUND_JOBS=false`).

## 4. Other Space-Track data we could use later (not building)

All terms below are **unverified** and are to be read together with section 1.

| Class | What it is | Possible use in Ephemeris | Terms to confirm |
|---|---|---|---|
| `cdm_public` | Public subset of conjunction data messages: TCA, miss distance, probability of collision, the two objects | A "published conjunctions" overlay next to our own screening, clearly labelled as from 18 SDS | Query frequency; whether CDM content may be displayed publicly (the full `cdm` class is restricted to owner/operators under separate agreements); attribution |
| `tip` | Tracking and Impact Prediction messages for re-entering objects | Re-entry window and location on the object popup; a "re-entries this week" list | Frequency; public display of predicted impact locations |
| `decay` | Observed and predicted decays | Set decay dates faster than the daily SATCAT. This would need a rule change (today only SATCAT sets decay) and your approval. | Frequency |
| `satcat` | Space-Track's SATCAT | An alternative or cross-check to the CelesTrak SATCAT. Also a source for the status information planned in migration 009. | At most once a day (to confirm) |
| `gp_history` / bulk history files | Historical element sets | Fill history gaps; supports the breakup replay (section 5) | Use the bulk files, not repeated API queries (to confirm) |
| `boxscore`, `launch_site` | Counts by country, and launch sites | Reference tables | Low risk; to confirm |

## 5. Parked ideas

These are appended to `docs/PLAN_AND_STATE.md` § 5 ("Open items"):

- filter chips: All / Active / Debris / Rocket bodies / Constellations;
- breakup-event replay with a time slider, labelled as a reconstruction;
- a "fragment of …" popup;
- a data-sources panel with the line "Not for safety-of-life use";
- live position refresh on a timer.

## Sources consulted (secondary; space-track.org itself not accessed)

- [spacetrack Python library: usage and rate limits](https://spacetrack.readthedocs.io/en/stable/usage.html)
- [spacetrack changelog (30/min increase, deprecated classes)](https://spacetrack.readthedocs.io/en/1.4.0/changelog.html)
- [brahe: Space-Track rate limiting](https://duncaneddy.github.io/brahe/latest/learn/ephemeris/spacetrack/rate_limiting.html)
- [apis.io mirrored Space-Track API specs (decay, tip, cdm_public)](https://apis.io/providers/spacetrack/)
- [Astro::SpaceTrack documentation (third-party restriction)](https://metacpan.org/pod/Astro::SpaceTrack)
- [orbitalradar.com glossary: Space-Track](https://orbitalradar.com/glossary/space-track)
- [Libre Space: agreement with US Space Command](https://community.libre.space/t/libre-space-signs-agreement-with-us-space-command/8175?page=2)
- [Spaceflight Now, 2005: redistribution restrictions](https://spaceflightnow.com/news/n0503/02observing/index2.html)
