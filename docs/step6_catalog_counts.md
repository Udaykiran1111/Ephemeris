# Step 6 — One source of truth for catalogue counts

Date: 2026-11-24 (Asia/Kolkata). No migration and no live database change (read-only queries only).

## Before (live values, 2026-11-24)
| Place | Label | Actual definition | Value |
|---|---|---|---:|
| Situation report PDF | "active payloads tracked" | all payloads, **including decayed** | 28,283 |
| Dashboard | "Total active count" | payload + SATCAT ops status + P B X, not decayed | 17,240 |
| Dashboard | "with live position" | active payloads with any TLE ≤ **30 d** (not a live position) | 16,563 |
| Explore | "tracking N real objects in orbit" | length of a bulk-positions response **capped at 5,000** | ≤ 5,000 |
| Globe | "N plottable objects" | positions propagated for the view (limit 20,000) | varies |
| System log | "INGEST ... processed N tracks" | timestamp = **now − 5 min** whenever epoch was a datetime | always "fresh" |

## After
`backend/catalog_stats.py` (`catalog-counts-v1`): one grouped query over `entities` + `tle_history_usable`
(quarantined element sets never count), nested tiers **all ⊃ in_orbit ⊃ active**, per tier: total, by type,
`with_current_elements` (newest usable element set ≤ 3 d — the severity model's stale threshold),
`with_stale_elements`, `without_elements`, plus `as_of` and written `definitions`. 60 s cache; ~0.3 s query.

| Consumer | Now |
|---|---|
| `GET /catalog/counts` (new, public) | the service itself |
| `GET /entities/stats/summary` | derived from the service; `with_tle`/`without_tle` = current (≤ 3 d) / not, for the requested tier; alerts-24h uses the default alert view |
| Situation report PDF | active payloads in orbit (SATCAT status) + how many have current elements |
| Explore | in-orbit objects with current elements (`useCatalogCounts` hook) |
| Dashboard | labels "with current elements (≤3 d)" / "stale or none" |
| Globe | "PLOTTED: N OBJECTS IN THIS VIEW" (explicitly not a catalogue count) |
| System log | real ingestion status and last recorded success from `ingestion_runs` |

Live after Step 6: all 71,291 · in orbit 35,590 (18,926 current) · active payloads 17,240 (16,460 current).

## Verification
142/142 offline tests; frontend build; TestClient run on scratch: `/catalog/counts` and
`/entities/stats/summary` agree for all three tiers; system log and situation PDF render.
Not covered: the assistant has no count tool, so it has no count path to align.
