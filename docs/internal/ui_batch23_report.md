# UI Batches 2 and 3: search, chips, inspector, scrubber, rail, alert pills, data sources

Done 2026-11-28 on branch `remediation/audit-2026-11`, after Part A (`335db21`). **Frontend only**: no backend
change, no database change, no live request, `backend/.env` untouched, scheduler left running. Inter, pure
black, `lib/objectColors.ts` and the glass panels are unchanged.

## 1. Done

| Item | What it does | Where |
|---|---|---|
| **Search first** | The search box is the first control in the left (Objects) panel; results drop down under it. | `components/shell/ObjectsPanel.tsx` |
| **Filter chips** | All · Active · Debris · Rocket bodies · Constellations. Counts from `GET /catalog/counts`: All = tier `in_orbit` total, Active = tier `active` total, Debris / Rocket bodies = `in_orbit.by_type`. The tooltip quotes each tier's definition from the same response. Dots use `lib/objectColors.ts`. Debris and Rocket bodies ask the server for that type (`object_type=`), so the 20,000-object request cap applies to the type alone. | `lib/globalFilters.ts`, `ObjectsPanel.tsx`, `pages/Dashboard.tsx` |
| **Freshness chips** | Fresh (element set < 3 d) and Stale / none, with counts for the chip's tier from `/catalog/counts` (`with_current_elements`; `with_stale_elements + without_elements`; the 3 d is `current_element_max_age_days`). | `ObjectsPanel.tsx` |
| **Object inspector** | Top of the right drawer for the selected object: type (dot + word), NORAD, element-set epoch, epoch age (fresh / stale against the same 3 d), element-set source, where the SATCAT fields came from (Part A), COSPAR ID, orbit summary. No probability wording (tested). | `components/shell/SidePanel.tsx` |
| **Scrubber** | Play / pause and 1x / 10x / 100x. One step per second at every speed (1 s, 10 s or 100 s of model time), so positions requests stay at most one per second; stops at +48 h; dragging or Live stops playback. | `components/shell/TimeScrubber.tsx` |
| **Event ticks** | Only real records inside ±48 h: Critical/High alerts (`/alerts`, last 48 h), saved screens (`/plan/screens`, at their launch time) and saved sweeps (`/plan/v2/saved-sweeps`, at window start). Signed-in only. With none, nothing is drawn. Each tick has a label and a text legend ("◆ saved screen or sweep (1)"). | `Dashboard.tsx`, `TimeScrubber.tsx` |
| **Tool-rail tooltips** | Each tool shows a tooltip with its name and key: O object, A alerts, I assistant, P plan (disabled, as before), D data sources; Esc closes the drawer. Keys are ignored while typing in a field. `aria-keyshortcuts` set. | `components/shell/IconRail.tsx` |
| **Alert pill wording** | Conjunction and co-orbital alerts carry an "inside screening radius (N km)" pill in the Alerts tab, the rail's alert list and the footer's newest-alert line. Never a probability (tested). | `lib/alertWording.ts`, `AlertsPanel.tsx`, `SidePanel.tsx`, `StatusFooter.tsx` |
| **Data-sources panel** | Rail tool D. Lists the CelesTrak element-set feeds with freshness from `/ingestion/status` (from the `ingestion_runs` ledger: required group, each named group, per-launch feeds summarised), the scheduler state, CelesTrak SATCAT, NASA imagery (Blue Marble NG, Black Marble 2016, static textures) and their attribution in plain text, and "Not for safety-of-life use." Space-Track appears only for the owner scope. The owner scope is read from the `Cache-Control: private` header that `backend/data_scope.py` puts on owner-scope responses. | `components/shell/DataSourcesPanel.tsx`, `api.ts` `fetchDataScope` |
| **Atmosphere rim glow** | Already on the workspace globe (`Globe.tsx` additive back-side halo, 1.06 R). Left as is; the perf budget passes with it on. No far-side dimming was added. | `Globe.tsx` (unchanged) |

## 2. Not done, or only partly

| Item | Why |
|---|---|
| **Constellations chip** | `/catalog/counts` has no constellation definition, so the chip is shown **disabled with "n/a"** and a tooltip saying so. It needs a definition (for example from CelesTrak group membership) and a count in `/catalog/counts`, which is a backend change. |
| **Freshness chips as a globe filter** | They show counts only. `/entities/positions/bulk` returns no element-set epoch per object, so the globe cannot be split into fresh and stale without a backend change (add the epoch or a freshness flag to each position). The panel says this in a line under the chips. |
| **Inspector source per element set** | Shows `provenance_data_source` from `/orbit_details`. The response does not name the exact source (CelesTrak or Space-Track) of the element set it used; for the owner scope that would need a backend field. |
| **Event ticks seen in the shots** | Only one tick existed in the window: saved sweep #1 (synthetic, B9). No Critical/High alert falls in the last 48 h (the alert monitors are inactive since 2026-10-19), and the saved screens are older than 48 h. |

## 3. Tests, build, budget

- New `tests/test_ui_batch23.py` (14 tests):
  - search first; the chip set and its `/catalog/counts` sources; Constellations unavailable; no hex colour in the panel;
  - freshness definitions; type chips filtered on the server;
  - the inspector fields with no probability wording;
  - the speeds and the one-step-per-second loop; ticks only from alerts, screens and sweeps;
  - one unique shortcut per tool, with a tooltip, `<kbd>`, `aria-keyshortcuts`, and no key capture while typing;
  - the pill wording in all three places and no probability wording in the alert UI;
  - the data-sources content, owner-only Space-Track and no URL;
  - the rim glow is present.
- Full suite **549/549** (`ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false`); `npm run build` (checks + `tsc -b` + Vite) OK.
- `docs/internal/perf_budget.md` passes (`tests/test_landing_budget.py`):

| Item | Budget | Now |
|---|---|---|
| Landing entry JS (gzip) | ≤ 200 KB | 182.7 KB |
| App CSS (gzip) | ≤ 16 KB | 13.3 KB |
| Workspace | separate chunk | Dashboard 151.4 KB gzip (was 146.7) |

Request budget:
- The data-sources panel makes two status reads when opened, and the scrubber's tick sources three small reads per workspace load (signed-in only). None of them repeats on a timer.
- Playback never exceeds one positions request per second.

## 4. Screenshots (`logs/screenshots/`, git-ignored)

| File | Shows |
|---|---|
| `ui23_global_chips_active.png`, `ui23_objects_panel_2x.png` | Search box first; chips All 35,494 · Active 17,139 · Debris 12,505 · Rocket bodies 2,443 · Constellations n/a; Fresh 16,446 / Stale-none 693 (Active) |
| `ui23_global_chips_debris.png`, `ui23_objects_panel_debris_2x.png` | Debris chip: coral dots only, 5,523 plotted (all debris the server could position; the rest have no element set), freshness for all in-orbit objects |
| `ui23_global_inspector.png`, `ui23_inspector_2x.png` | ISS selected: epoch 2026-11-27 03:17:57 UTC, "16 h old · fresh", source, SATCAT copy, COSPAR 1998-067A, LEO 413 × 423 km · 51.6°; SATCAT block shows "not available" for RCS and "none recorded" for decay (Part A) |
| `ui23_scrubber_2x.png` | Playing at 100x (+10 min after 6 s), speed switch, one real tick (saved sweep #1) and its text legend |
| `ui23_rail_tooltip_2x.png` | Rail tooltip "Data sources  D" |
| `ui23_global_data_sources.png`, `ui23_data_sources_2x.png` | Data-sources panel opened with the D key: "Not for safety-of-life use.", CelesTrak feeds with ledger freshness (active 1.8 h ago, named groups, 9 per-launch feeds), scheduler, SATCAT, NASA imagery credits |
| `ui23_plan.png` | Plan tab (unchanged; glass panels on black) |

Report: `ui23_screenshots_report.json`. **52 requests, all to 127.0.0.1; none blocked; no external host.**

**How (read-only, no writes):**
- `vite preview` of the production build with `frontend/vite.readonly.config.ts`, which proxies `/api` to the read-only screenshot API on **:8010**.
- Your own API was already running on :8000 (`uvicorn backend.main:app`, started 2026-11-27 22:05), so I did not use that port and left the process alone.
- Before I noticed it, three read requests went to it: `GET /catalog/counts`, `GET /ingestion/status` and `GET /openapi.json`.
- `tools/ui/serve_readonly_api.py`: read-only pool; audit writer a no-op in that process. `/orbit_details` is no longer refused (it is local-only since Part A); its incident lookup is stubbed so no embedding model loads.
- `tools/ui/screenshots_b23.py`: headless Chrome via DevTools, throwaway profile, every non-localhost request failed and logged, one-hour analyst token for the synthetic B9 user.
