# UI Batch 1: Inter, pure black, one object-colour source, glass panels

Done 2026-11-27 on branch `remediation/audit-2026-11`. Scope: PLAN_AND_STATE § 7, items Font, Object colours (with its sub-rules), Panels, plus pure-black backgrounds. **Frontend only**: no backend change, no database change, `backend/.env` untouched, scheduler left running. One approved install: `@fontsource-variable/inter` 5.3.0 (OFL-1.1).

---

## 1. What changed

| Item | Change |
|---|---|
| **Font** | `src/fonts.css` (previously unused, held a Google Fonts `@import`) now imports `@fontsource-variable/inter/wght.css` only: upright weights 100–900, no italics. Vite copies the WOFF2 files into `dist/assets`, so they are served from our own origin. Stack in `--font-ui`: `-apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter Variable", Inter, "Segoe UI", sans-serif` ("Inter Variable" is the family name the package declares). `index.css` imports `fonts.css` first and points `--font-sf/--font-body/--font-display` at it. San Francisco is not bundled; it appears only as the visitor's own system font. |
| **Where** | App (all tabs), landing page, and the saved Plan screens and sweeps shown in the Plan tab. **Not changed:** the Plan PDF exports, which the backend renders (out of scope here). |
| **Tabular numbers** | `.tabular-nums`/`.tnum` in `fonts.css`; applied to the scrubber clock (already), scrubber ticks and status line, status footer, Objects panel freshness counts, landing hero caption and landing stats. |
| **Pure black** | `#000` for `--bg-void`/`VOID_COLOR`, the landing root and hero styles, the route loading screen, the workspace frame behind the globe (was a navy radial gradient), the tab-switch dim overlay (`bg-black/70`), the scrollbar track. Both globes render with a transparent clear colour over that black. The Plan strip canvas already filled `#000000` (now tested). |
| **Object colours** | New `src/lib/objectColors.ts` is the single source: payload `#ffffff`, rocket body `#6cb4ff`, debris `#ff8fab`, unknown `#8a8f98`, plus labels and the outline spec. `Globe.tsx` (re-exports it for old imports), `HeroGlobe.tsx`, `ObjectsPanel.tsx` and `Home.tsx` import it. The stale, unused second palette in `tailwind.config.js` was removed. |
| **White-dot outline** | Globe: a second instanced mesh of slightly larger (×1.5) black spheres at 60 % opacity, back faces only, behind payload dots; it follows selection scaling and is never picked by the raycaster. Hero: a second, larger dark point cloud of the payload points, drawn first. Panel dot: a 1 px `rgba(0,0,0,.6)` ring. |
| **Colour never the only cue** | Objects panel: rows already read dot + word + count; added "Dot colour on the globe = object type, named in each row above; the selected object is ringed." Search rows keep the type in words. Landing hero caption: "● white dot = active payload". |
| **Severity palette** | Unchanged (`#e66767`, `#ec835a` in `SidePanel.tsx`) and tested to stay separate (ΔE76 ≥ 20 from debris coral). |
| **Panels** | `GLASS`/`PANEL` (`shell/glass.ts`) now use `.glass-surface` (`index.css`, components layer): `rgba(0,0,0,.62)`, blur 10 px (was 24 px), hairline border at 10 % white, 0.5 px on high-DPI screens. The workspace tab bar now uses the same surface. Every floating panel on every tab shares it. |

## 2. Tests and budget

- New `tests/test_ui_object_colors.py` (11 tests):
  - the owner's colour values; every consumer imports the one file;
  - **no second palette** anywhere in `src` or the Tailwind config: this is the "fails if they diverge" test;
  - severity palette unchanged and separate; outline and legend text present;
  - no external font host anywhere; the exact stack; no San Francisco font file;
  - tabular numbers; pure-black backgrounds; the glass surface;
  - and, when `dist` exists, the built bundle carries `inter-latin-wght-normal*.woff2` and no Google Fonts URL.
- Full suite **541/541** (`ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false`); frontend build OK (type check + checks).
- **`docs/internal/perf_budget.md` still passes** (`tests/test_landing_budget.py`, against this build):

| Item | Budget | Now |
|---|---|---|
| Landing entry JS (gzip) | ≤ 200 KB | 182.6 KB |
| App CSS (gzip) | ≤ 16 KB | 13.2 KB |
| Workspace | separate chunk | Dashboard chunk, 146.7 KB gzip |
| New: font | (not budgeted) | one 48 KB WOFF2 for a Latin-only page; other subsets only if their characters appear |

Rendering cost: the globe adds one draw call (payload outlines, about 17k instances of the same 6×6 sphere); the hero adds one point cloud. The lighter blur (10 px instead of 24 px) is cheaper than before.

## 3. Screenshots (`logs/screenshots/`, git-ignored)

| File | What it shows |
|---|---|
| `ui1_landing.png` | Black landing; Inter display/body; white hero dots with dark rings; caption legend "● white dot = active payload" |
| `ui1_global_day_antarctica.png` + `_detail2x` | Day side over Antarctica (polar day; Sun dec −21°): white payload dots each with a dark ring, clearly visible over the ice |
| `ui1_global_day_sahara.png` + `_detail2x` | Day side over the Sahara and Arabia (the brightest land in the day texture) |
| `ui1_global_day_inorbit.png` + `_detail2x` | "In orbit" view, day side over South America: legend rows Payloads 20,494 · Rocket bodies 2,443 · Debris 12,505. White payloads and coral debris are clearly separate. Blue rocket bodies are only about 7 % of objects, so few are visible at this scale. The globe plots 20,000 of 35,494 (existing `limit`). Retaken alone (`--only`), because the first run captured it before the in-orbit positions arrived; report `ui1_screenshots_report_inorbit.json`: 22 requests, all local. |
| `ui1_global_night.png` + `_detail2x` | Night side over Asia: white dots over city lights |
| `ui1_plan.png`, `ui1_plan_sweep.png` | Plan tab: black glass panels, hairlines; saved synthetic sweep #1 opened (read-only GET) with the tier strip canvas on black |

**Cloud band: not possible with the current texture.** The day map is NASA Blue Marble NG *base* (cloud-free). The brightest day-side backgrounds the globe actually has are Antarctic ice and desert; both are shown. A clouds layer would be a new texture and a separate decision.

**Measured in the browser** (`ui1_screenshots_report_main.json`):
- body font stack resolved as above; `document.fonts.check('Inter Variable') = true`; the only face loaded is `Inter Variable 100 900`, Latin subset;
- body background `rgb(0, 0, 0)` on landing, Global and Plan;
- **116 requests, all to 127.0.0.1/localhost; 0 blocked; 0 external hosts.**

**How they were taken (no live requests, no writes):**
- `vite preview` of the production build;
- `tools/ui/serve_readonly_api.py`: a bare FastAPI app with only the entities, alerts, auth, launches, plan, ingestion and catalog routers. Every connection is `default_transaction_read_only = on`. No `backend.main` (no seeding, no RAG model load, no loops); the APOD/news router, which calls upstream, is not mounted.
- `tools/ui/screenshots.py`: headless Chrome over the DevTools protocol with a throwaway profile and background networking off. Every request is intercepted; anything not on localhost is failed and logged. Camera angles come from the current GMST and Sun position.
- The Plan tab used a one-hour analyst token for the synthetic B9 user, injected into the throwaway profile only.

## 4. Findings (pre-existing, backend; not changed here)

1. **Every read writes an audit row.** `GET /entities/positions/bulk`, `/entities/positions/compact`, `/entities` and `/alerts` call `backend/audit.py` `log_action` (an INSERT into `audit_log`) on every request. On the live API, each globe load and each 30-s landing poll adds a row.
   - Under the read-only pool those inserts were refused (49 times in the first run). The awaited ones made the positions request fail, so the first globe shots had no dots.
   - The screenshot server now replaces `log_action` with a no-op in its own process only.
   - Worth a decision: audit only writes and sign-ins, or sample reads.
2. **Live CelesTrak request with a spoofed User-Agent.** `GET /entities/{id}/orbit_details` (`get_or_fetch_satcat_metadata`, `backend/routers/entities.py` ≈ line 680) fetches `celestrak.org/satcat/records.php` with a Chrome/Mozilla User-Agent whenever an object's SATCAT metadata is not cached. It breaks the honest-UA rule and the "no request from the API" rule. Selecting an object on the globe can trigger it. The screenshot server refuses that path (403) and the browser blocks it.
3. **`frontend/.env` sets `VITE_API_URL=http://localhost:8000`**, so builds call the API cross-origin instead of through `/api`. That is fine for local use, but a deployed build would need its own value. The screenshot server therefore enables the same CORS policy as `backend.main`.

## 5. Files

`frontend/package.json`, `package-lock.json`, `tailwind.config.js`, `src/fonts.css`, `src/index.css`, `src/tokens.css`, `src/App.tsx`, `src/lib/constants.ts`, `src/lib/objectColors.ts` (new), `src/components/Globe.tsx`, `src/components/HeroGlobe.tsx`, `src/components/StatusFooter.tsx`, `src/components/shell/glass.ts`, `src/components/shell/ObjectsPanel.tsx`, `src/components/shell/TimeScrubber.tsx`, `src/pages/Dashboard.tsx`, `src/pages/Home.tsx`, `src/pages/landing.css`; `tests/test_ui_object_colors.py` (new); `tools/ui/serve_readonly_api.py`, `tools/ui/screenshots.py` (new).
