# Security audit (2026-12-06)

The audit attacked the application at the state after "Deploy 9" and the public-exposure fix 3b. Findings are
reproduced with the FastAPI test client, ReportLab directly, or a scratch database (`ephemeris_seed_verify`, a copy
of the clean seed). The live database was only read. The production compose rehearsal could not run, because the
laptop had 2.7 GB of free RAM against the 6 GB needed. Checks that need it are marked **unverified**.

Severity: **High** = exploitable now with real impact (fixed in this audit, one commit each). **Medium** = fix
before or soon after launch. **Low / Info** = hardening or by design.

## Findings

| ID | Sev. | Finding | Evidence (how reproduced) | Fix / recommendation |
|---|---|---|---|---|
| S-01 | **High** (fixed `e2fe383`) | No request-body limit. FastAPI read and parsed any body before auth, so one unauthenticated client could exhaust the single API worker's memory. | A 40 MB JSON body to `POST /auth/login` was accepted and parsed (401 after 0.5 s); the same to `/plan/v2/sweeps` with no token was accepted. | `backend/bodylimit.py`, the outermost ASGI middleware: 413 for a declared `Content-Length` over `MAX_REQUEST_BYTES` (6 MiB); chunked bodies are cut off at the limit (FastAPI turns that into 400). Caddy `request_body max_size 6MB`. `tests/test_body_limit.py`. |
| S-02 | **High** (fixed `9ea4887`) | A crafted JWT caused a 500 on every protected route without the secret, and a signed token without `exp` never expired. | Unsigned token whose header is 50,000 nested `[` → `GET /cases` 500 (PyJWT 2.13 raised `RecursionError`, PYSEC-2026-4142). An HS256 token with no `exp` → 200. Library messages were echoed in the 401. | `decode_token`: 4 KB cap, any failure → one 401 "Invalid or expired token.", requires `exp`, `sub`, `role`. PyJWT 2.13.0 → 2.15.0 (15 advisories). `tests/test_jwt_hardening.py`. |
| S-03 | **High** (fixed `e5accf4`) | ReportLab markup injection in PDFs. Case notes (any analyst can edit them) went into `Paragraph` markup unescaped. | Notes `<img src="/path/x.png"/>` → the server-side image file is embedded in the case PDF (any image readable by the API can be exfiltrated). Notes `see <b>bold` → `ValueError`, so that case can no longer produce a report. An `http://` image source raised OSError locally: SSRF **unverified**. | `backend/pdf_text.py` `SafeParagraph`, used by all four PDF modules: strips `img`/`a`/`link`/`onDraw`/`seq*`/`span`, and renders unparsable text escaped; notes and author are escaped. `tests/test_pdf_text.py` (also checks that raw ReportLab would embed the image). |
| S-04 | Medium | `POST /auth/login` with a password over 72 bytes → 500 (bcrypt 5 raises `ValueError`); such attempts are not counted as failures. | `{"username":"nobody","password":"p"*100}` → 500. | Add `max_length` (username 64, password 72 bytes) to the login model and reject with the same 401; cap at 72 bytes in `backend/accounts.py` too. |
| S-05 | Medium | Saved V1 Plan screens are visible to every analyst: `GET /plan/screens`, `/plan/screens/{id}` and `/export` filter by data scope only, not by owner. Sweeps are per-user. | Code: `screen_store.get_screen` / `list_screens` have no owner filter; `created_by` and the uploaded object name are returned. | Owner decision: if screens are personal, filter by `created_by` like `sweep_store` (owner/admin see all); if team-shared, say so on the privacy page. |
| S-06 | Medium | Public routes call third parties on every request, with no cache: `/mission/weather` (any `lat`/`lon` → Open-Meteo), `/public/apod`, `/public/space-news`, `/launches/upcoming`. One IP may make 600 requests a minute, getting the VM's IP or the NASA key throttled. | Code: `routers/public.py` keeps only a fallback copy; `plan/weather.py` fetches each time. | Cache successful responses for 10–30 min (weather keyed by rounded lat/lon, or allow only the known launch sites), and give these routes a lower per-IP limit (e.g. 30/min). |
| S-07 | Medium | CPU-heavy public routes share the general 600/min per-IP limit (e.g. `/entities/positions/bulk` ~0.7 s CPU each), so one IP can saturate the single API worker. | Timings from Ops step 2; limit from `ratelimit.py`. **Unverified** against the VM. | Per-route budgets for bulk positions, look-angle and orbit details (e.g. 30/min per IP); Caddy response caching for `/api/entities/positions/compact`. |
| S-08 | Medium | Python dependency advisories (pip-audit, 136 pins): Pillow 12.3.0 (≈45, mostly image-decoder DoS/overflows), aiohttp 3.14.3 (17), urllib3 2.7.0 (3), WeasyPrint 69.0 (2), pyasn1, dnspython, certifi, brotli, multidict, oauthlib, opentelemetry-api, setuptools, filelock; chromadb 1.5.9 (5, no fix). | `pip-audit -r requirements.txt --no-deps` in a separate venv. Exposure is low: after S-03 Pillow opens only the bundled logo; aiohttp, urllib3 and oauthlib are client-side libraries of the LLM/RAG stack; Chroma is embedded (no server). | Upgrade in one dependency pass with the full suite and an arm64 build: urllib3 2.8.0, aiohttp 3.14.4, certifi, pyasn1 0.6.5, brotli 1.2.1, multidict 6.9.1, dnspython 2.9.2, Pillow 13.0.0 (major). **Remove WeasyPrint**: never imported (docstring only); also drop its Pango/HarfBuzz libraries from `deploy/api.Dockerfile`. |
| S-09 | Medium | npm audit: react-router 6.x open-redirect advisories (shipped to the browser), plus Vite/esbuild/source-map-js/postcss/nanoid (build-time only). | `npm audit`: 4 high, 3 moderate. No `navigate()`/`<Link to>` with a user-controlled target exists (grep), so the open redirect has no entry point. | `npm audit fix` (in-range react-router upgrade), then build; Vite 5 → 8 is a separate major upgrade. The dev server is never deployed. |
| S-10 | Low | The role is taken from the token for its 12 h lifetime: demoting a user takes effect only at the next login. Disabling an account takes effect at once in production. | `backend/auth.py` reads `role` from the payload. | Acceptable for a small team; or look up the role with the disabled check (30 s cache). |
| S-11 | Low | `audit_log` keeps the full assistant question, case-update bodies (notes) and logins, forever. It holds no IPs or passwords. | Schema plus the `log_action` call sites (privacy page lists them). | A retention rule (e.g. 12 months) and a note in RUNBOOK; already disclosed on `/privacy`. |
| S-12 | Low | The API container can reach the cloud metadata address (169.254.169.254), because it is on `edge` for Gemini. After S-03 no user-controlled URL fetch is known. | Compose networks. **Unverified** on Oracle. | On the VM, keep IMDS legacy (v1) endpoints disabled (instance → Instance metadata service → "Version 2 only"); optionally a `DOCKER-USER` iptables rule dropping 169.254.169.254 from Docker networks. |
| S-13 | Low | 422 validation errors echo the submitted input; some Plan `ValueError`s pass their message through (`routers/plan.py:310`). | `GET /entities/notanint` → 422 with `input`. | Acceptable (authenticated Plan routes; no secrets in inputs). Optionally strip `input` from 422 bodies in production. |
| S-14 | Low | The session token is in `localStorage`, readable by any script on the origin. | `frontend/src/api.ts`. CSP `script-src 'self'` and no `dangerouslySetInnerHTML` / `innerHTML` anywhere in `frontend/src` limit XSS. | Keep the CSP strict; an httpOnly cookie would need CSRF protection. |
| S-15 | Info | `web` drops all capabilities except NET_BIND_SERVICE, runs as uid 10002 with no-new-privileges; binding 80/443 relies on Docker's default `ip_unprivileged_port_start=0`. | Compose and Dockerfile; **unverified** (rehearsal not run). | The smoke test covers it; if Caddy cannot bind, add `sysctls: net.ipv4.ip_unprivileged_port_start: 0` to `web`. |

## Medium findings: status (2026-12-08)

| ID | Status | What was done |
|---|---|---|
| S-04 | fixed | An over-long password (> 72 bytes) or username (> 64 characters) is a normal failed login: the same 401 "Invalid username or password", counted against the IP and the account, never a 500 and never echoed. `backend/accounts.py` refuses passwords over 72 bytes when an account is created or reset. Tests in `tests/test_production_hardening.py` (route and through the app). |
| S-05 | fixed (owner decision: personal) | Saved V1/OEM screens are per user, like sweeps: list, read and export only for the creator (404 for anyone else, the owner included). Rows with no recorded creator are visible to the owner scope only. No migration was needed (`created_by` already existed); the SQL was checked read-only on `ephemeris_seed_verify`. Tests in `tests/test_screen_store.py`; QA runner check 3.14; TEST_GUIDE 3.14; privacy page. |
| S-06 | fixed | `backend/upstream_cache.py`: APOD, space news, Open-Meteo weather (coordinates rounded to 0.1°) and upcoming launches are fetched at most once per 15 min per key (`PUBLIC_UPSTREAM_TTL_S`), single flight, last good value on failure with a 60 s back-off, at most 256 keys. `ENABLE_PUBLIC_UPSTREAM=false` makes no outside request at all. `tests/test_upstream_cache.py`. |
| S-07 | fixed | Per-IP route budgets in `backend/ratelimit.py`, checked before the general 600/min: positions bulk/compact 60/min (the time scrubber's designed one request per second), orbit details 12/min (≈ 3 s CPU each), look angles 30/min, PDFs 10/min, outside-service routes 30/min. Each has an env override. `tests/test_route_budgets.py`. Residual: 60 bulk requests a minute that all miss the 60-s cache could still use most of one core. |
| S-08 | fixed except chromadb | aiohttp 3.14.4 (yarl 1.25.1), urllib3 2.8.0, Pillow 13.0.0, certifi 2026.10.18, dnspython 2.9.2, multidict 6.9.1, pyasn1 0.6.5, filelock 4.3.0, oauthlib 4.0.1, OpenTelemetry 1.45.2, setuptools 84.1.0. WeasyPrint removed with pydyf, tinycss2, tinyhtml5, cssselect2, pyphen, fonttools, zopfli, brotli and webencodings (nothing else used them), and the Pango/HarfBuzz layer is gone from `deploy/api.Dockerfile`. pip-audit afterwards: only chromadb 1.5.9 (5 advisories, no fixed release; embedded, no server). The arm64 image build is **unverified** until the rehearsal or the VM. |
| S-09 | fixed | react-router-dom 6 → 7.18.7 (no 6.x release fixes the advisories) and Vite 5 → 8.4.1 with @vitejs/plugin-react; `npm audit`: 0 vulnerabilities; build passes. |
| S-12 | documented | DEPLOY_ORACLE step 3: set the instance metadata service to "Version 2 only", with a `curl` check; LAUNCH_CHECKLIST line. |

## Open access re-run (2026-12-08, AUTH_MODE=open, no accounts)

Relevant parts of this audit re-run against the anonymous surface (backend/identity.py, tests/test_open_access.py,
smoke `--open-access --allow-writes` 26/26 against a production-mode API on the scratch database).

| Area | Finding | Severity | Status |
|---|---|---|---|
| Identity | Browser id: 128 random bits, HttpOnly, Secure, SameSite=Lax, 180 days; only a SHA-256 prefix is stored; malformed ids replaced | — | as designed, tested |
| Owner scope | A forged or real owner token could select Space-Track data | Critical if open | closed: tokens ignored in open mode, scope always shared; deploy check still refuses Space-Track rows |
| Shared state | Acknowledge/close changed the shared alert for everyone | High | fixed: personal marks in `visitor_alert_marks` (migration 015); the `alerts` row is never updated |
| Cases | All cases were listed/editable by any analyst | High | fixed: every case route, case PDF, alerts and tracking filtered by the browser (404 otherwise) |
| System log | `/entities/stats/system_logs` would show other visitors' case titles | High | fixed: 404 in open mode |
| Sign-in | Login endpoint reachable | Medium | 404 in open mode; owner login kept for `AUTH_MODE=login` (local) |
| V1 screens | Unbounded queue: each request loaded the catalogue, then waited for a worker slot | High (DoS) | fixed: one screen per browser, global admission 2 running + 1 waiting (409 "try again in a minute"), 20 screens/IP/hour |
| V2 sweeps | Cookie can be dropped to evade per-browser limits | Medium | per-IP 6 sweeps/hour on top of 1 running + 1 queued globally |
| Uploads | Permanent stored uploads up to 5 MiB under only the general 600/min | Medium | `upload` route budget 20/min; body cap unchanged |
| Rate limits | Per-user key absent without accounts | Medium | per-browser key replaces the token subject; per-IP still applies |
| Audit log | Would fill with anonymous rows | Low | visitor actions not logged (privacy page says so) |
| Assistant | Gemini cost | — | global daily cap (ASSISTANT_DAILY_CAP) and per-browser cap, offline fallback: unchanged |
| Cookie Secure off | `COOKIE_SECURE=false` in production | Medium | refused by `deploy.check` / startup |

Not changed: CSRF stays low risk (JSON bodies, CORS limited to the site's origin, SameSite=Lax). A visitor who
clears cookies loses access to their own items; that is stated on the Terms page.

## Checks that found nothing to fix

| # | Area | Result |
|---|---|---|
| 1 | Route table (69 routes) | 27 public, 9 login, 32 analyst, 1 supervisor (`DELETE /cases/{id}`). Public routes return catalogue data, health and ingestion state; 3b removed usernames, audit events and case titles from public routes. Cases are team-shared by design. |
| 2 | SQL built from strings | Eight f-string queries, all interpolating constants (column lists, `CONSTELLATION_PATTERN`, filters chosen from fixed strings). User values are always `$n` parameters; the assistant's tools use parameters (`ILIKE $1`). |
| 3 | Outbound requests from the API | Fixed hosts only: Gemini, Anthropic/Groq (unused on the VM), NASA APOD, Spaceflight News, Launch Library, Open-Meteo. No user-controlled URL (no SSRF) apart from the S-03 path, now closed. CelesTrak and Space-Track are fetched only by the pipeline, never by the API. |
| 4 | Uploads | OEM / V1 / V2 documents capped at 5 MiB and 2,000 states after reading; S-01 now caps the read itself. A JSON nesting bomb → 400 (parser error), not 500. |
| 5 | Rate limits and lockout | Every path except `/health` passes the per-IP / per-user limiter; the per-user key is taken only from a verified token; the limiter state is bounded (idle keys dropped past 50,000). Login: per-IP failures 30/15 min, per-user lockout 5 → 15 min. Caddy (2.x) does not trust client `X-Forwarded-For` (no `trusted_proxies`), so the IP cannot be spoofed: **unverified** on the stack. |
| 6 | JWT and passwords | HS256 only (`alg=none` → 401); production refuses secrets below 32 random bytes; bcrypt cost 12; 12 h tokens; uniform login errors with a dummy hash. Gaps were S-02, S-04 and S-10. |
| 7 | XSS | No `dangerouslySetInnerHTML`, `innerHTML`, `insertAdjacentHTML` or `document.write` in `frontend/src`; assistant answers render as React text. The PDF side was S-03. |
| 9 | Secrets in git history | All 81 commits: no API-key, private-key or age-key patterns. Database URLs are only the dev default on 127.0.0.1:5435 (plus a one-character test placeholder). No `.env` file was ever committed (only `deploy/.env.production.example`, empty). `DEV_JWT_SECRET` is in code but refused in production. |
| 11 | Docker / Caddy | Only Caddy publishes ports; db on an internal network, never published; api, web and tools are non-root with `cap_drop: ALL` and no-new-privileges; Caddy admin API off; headers HSTS, CSP (`frame-ancestors 'none'`), nosniff, DENY, Referrer-Policy, no Server header; `/api/docs`, `/redoc`, `/openapi.json` 404 at Caddy and disabled in the app. Live behaviour **unverified** (rehearsal). |
| 13 | Backup keys | Dumps are streamed into `age` (no plaintext on disk); only the public recipient is in the env file; the private key is mounted only for a restore run and documented as never kept on the VM; sha256 is checked before decrypting; backup directory 700, uid 10003. The rehearsal's throwaway keys (`deploy/.rehearsal/`, scratch `drill/key`) are git- and docker-ignored. |
| 14 | Space-Track boundary | One Space-Track-only ISS element set (perigee 123.4567 km) was planted in the scratch seed copy. Its marker was seen **only with the owner token** on `/entities/1/history`, `/entities/1/orbit_details` and `/entities/norad/25544/orbit_details`; it was never seen unauthenticated or as analyst `ana` on those or on `/entities/1`, `/position`, `?q=ISS`, `/positions/compact` or `/lookangle/overhead`. The assistant requires a login. No API route reaches Space-Track. Sweep workers never query the database; startup always resolves the view mode (the "fallback" default is never used by a running API). On the public VM, `deployment_check` refuses any Space-Track row or owner id. The planted row was deleted afterwards. |

## Not covered

The live stack behaviour (Caddy headers, CORS, rate limits through the proxy, non-root port binding, scheduler
and monitor silence, backup round trip) is the job of `deploy/smoke_test.sh`. It is written, but did not run
because of memory. A dependency upgrade pass (S-08, S-09) and the Medium findings are left to the owner.
