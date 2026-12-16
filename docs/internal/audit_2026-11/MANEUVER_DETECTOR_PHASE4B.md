# EPHEMERIS — Phase 4B: Independent Maneuver Evidence Research

**Research date:** 2026-10-19 (Asia/Kolkata).  This was public-web research only: no code, database, schema, migration, configuration, ingestion, background job, Docker resource, or bulk dataset changed.

## Decision

A small event-evidence/provenance pilot is feasible. A labelled performance-validation pilot for the current inclination-rate detector is not: the usable sources document altitude/reboost operations, public timing is only day-level for the overlapping events, retained TLE brackets are 13 and 25 days, and no defensible non-maneuver control was found. No metric, threshold conclusion, or claim that an event caused a TLE change is made here.

## Method and existing-history boundary

The prior reports record ISS (`NORAD 25544`) history intervals, not event truth: 2026-08-27 03:27 UTC -> 2026-09-09 04:13 UTC; 2026-09-18 UTC -> 2026-10-13 UTC; and C10 on 2026-10-13. The first has a rounded perigee rise of about 3.572 km; C10 is a low-rate non-alert but is not a non-maneuver label. [CelesTrak's Space Stations table](https://celestrak.org/NORAD/ELEMENTS/table.php?FORMAT=2le&GROUP=stations) maps `ISS (ZARYA)` to 25544, but does not label events.

Definitions: **confirmed reboost** and **confirmed conjunction avoidance** require an authoritative report of a completed burn. **Planned/cancelled** is not a negative label. A **supported event match** requires object identity plus event-window overlap; it never means a TLE change was caused by the event. `unknown` is the default if object/time/negative evidence is inadequate.

## Candidate-event register

| ID | Object and class | Publisher, publication date, source, and exact supporting evidence | Event time and uncertainty | Available-history relationship / label |
| --- | --- | --- | --- | --- |
| P1 | ISS (ZARYA), 25544. **Confirmed reboost** by berthed Cygnus XL. | NASA; Mark A. Garcia; 2026-08-27 14:55 page timestamp; [Spacewalk Preps, Biomedical Science as Station Boosts Orbit on Thursday](https://www.nasa.gov/blogs/spacestation/2026/08/27/spacewalk-preps-biomedical-science-as-station-boosts-orbit-on-thursday/). It reports Cygnus fired for “20 minutes, 43 seconds” and lifted ISS orbit. | 2026-08-27, “today” plus duration; no ignition UTC time. Day-level only. | Exact object mapping and date overlap with 2026-08-27 -> 2026-09-09. The 03:27 endpoint may be before or after the burn. **Event: supported_maneuver. Pair: unknown.** |
| P2 | ISS (ZARYA), 25544. **Confirmed reboost** by Cygnus XL. | NASA; Mark A. Garcia; 2026-09-25 12:18 page timestamp; [NASA, Northrop Grumman Complete Cygnus XL Space Station Reboost](https://www.nasa.gov/blogs/spacestation/2026/09/25/nasa-northrop-grumman-complete-cygnus-xl-space-station-reboost-2/). It says Cygnus fired “for 18 minutes” and adjusted ISS apogee and perigee. | 2026-09-25 before publication; ignition time absent. Day-level only. | Exact object mapping; date lies inside 2026-09-18 -> 2026-10-13. **Event: supported_maneuver. Pair: unknown** because the bracket is about 25 days. |
| P3 | ISS (ZARYA), 25544. **Confirmed, independently instrumented reboost.** | NASA Glenn/GIPOC; modified 2026-04-21; [Progress 93P Reboost on GMT 2026-04-16](https://gipoc.grc.nasa.gov/pims/pimsdocs/public/ISS%20Handbook/hb_vib_vehicle_Progress_93P_Reboost_2026-04-16.pdf). It reports a coherent acceleration step “beginning near GMT 02:34:18,” about 4m48s, with empirical ΔV about 0.25 m/s. NASA's [same-day ISS post](https://www.nasa.gov/blogs/spacestation/2026/04/16/station-orbits-higher-as-crew-runs-new-science-experiments/) separately reports completion. | About 2026-04-16 02:34:18 UTC; duration about 4m48s. Strongest timing source found. | Prior reports evidence Aug.-Oct. ISS examples, not April coverage. **Event: supported_maneuver. Local-history match: unknown.** Future archive target only. |
| P4 | ISS (ZARYA), 25544. **Confirmed, pre-planned conjunction-avoidance maneuver.** | NASA; Mark A. Garcia; 2025-04-30 18:48 page timestamp; [Station Maneuvers to Avoid Orbital Debris](https://www.nasa.gov/blogs/spacestation/2025/04/30/station-maneuvers-to-avoid-orbital-debris/). It reports Progress 91 fired at 6:10 p.m. EDT for 3m33s and calls it a pre-planned Debris Avoidance Maneuver. | 2025-04-30 18:10 EDT = 22:10 UTC (time-zone conversion); duration 3m33s. | No retained 2025 ISS history was evidenced. **Event: supported_maneuver. Local-history match: unknown.** It is not a routine reboost or control. |
| N1 | Neil Gehrels Swift Observatory, 28485 (catalogue mapping in NASA's [Swift Boost technical presentation](https://assets.science.nasa.gov/content/dam/science/astro/programs/physics-of-the-cosmos/events/2026/aas_jan2026/joint-pag/Kennea_TDAMM_SIG_Swift_Boost.pdf)). **Planned boost cancelled.** | NASA Headquarters; Lauren E. Low; 2026-08-19; [NASA Updates Next Steps for Commercial Swift Boost Mission](https://www.nasa.gov/news-release/nasa-updates-next-steps-for-commercial-swift-boost-mission/). NASA says LINK “will not capture or boost” Swift as planned, while later proximity operations remained contemplated. | Decision reported 2026-08-19; no planned burn interval. | No local Swift history established. **Unknown.** Cancelling one proposed boost does not prove no Swift maneuver in an interval. |

P1-P4 are independently sourced physical events with distinct classes: P1-P3 reboosts, P4 conjunction avoidance. P1/P2 describe altitude changes, whereas this detector uses inclination rate. They can exercise a general event register, but are not automatically expected positives for this plane-element heuristic.

## Non-maneuver controls

I searched for defensible controls as well as positives, including NASA/ISS operations records, NASA Swift material, CelesTrak identity records, and Phase 3 fixture-object/August-2026 windows. No source met the required `supported_non_maneuver` standard: an authoritative object-specific statement covering a defined interval and supporting no maneuver, or an equivalently governed complete operations record.

The following must remain `unknown`, not controls: C10's low-rate ISS pair; public-report non-results for C1-C8; cancelled Swift plan N1; and below-threshold or quiet-looking TLE pairs. Public silence is not negative evidence. The defensible non-maneuver-control count is **zero**, so no binary metric denominator may be formed.

## Feasibility and recommendation

An auditable event register is feasible: P1/P2 match the ISS object and overlap known retained-history intervals; P3 demonstrates seconds-level agency evidence with duration and ΔV; and Phase 4A will retain exact source-TLE IDs, hashes, configuration, and run context for future results.

Blockers to detector validation are: broad P1/P2 brackets; absent original pair IDs on historical alerts; zero independently supported negative intervals; no evidence that these positives are inclination-changing; and lack of representativeness beyond ISS. TLE mean-element deltas remain non-causal without further evidence.

**Recommendation:** proceed only with a small labelled evidence/provenance pilot, not detector-performance evaluation or threshold tuning. Freeze exact ISS rows bracketing P1/P2 (and P3/P4 if retained), raw lines/hashes/source/fetch metadata, citations, UTC event window, timing precision, event class, and matching rationale. Mark broad brackets `event_window_overlap`, never `event_caused_tle_change`.

Before scoring, acquire a governed operator/agency maneuver-history source with documented coverage sufficient for both positives and true non-maneuver windows. Pre-register target definition (general versus inclination-changing maneuver), event tolerance, pair selection, provenance exclusions, and broad-gap handling. Report `supported_maneuver`, `supported_non_maneuver`, and `unknown` separately.

## Search record and limitations

Public web research occurred 2026-10-19. Example queries:

```text
site:nasa.gov ISS reboost August 2026 date Progress
site:nasa.gov ISS reboost October 2026 date Progress
site:nasa.gov 2026 "ISS" "collision avoidance maneuver"
site:nasa.gov "Swift" "28485" LINK boost August 2026
site:celestrak.org "ISS (ZARYA)" 25544
```

Phase 3 already searched exact C1-C9 objects and August-2026 windows and found no independent citable event record; this work does not reclassify them. Search results are not complete operations logs. Overlap statements use earlier audit endpoints, not a new database query, detector replay, or evidence of TLE causation.

## Files modified

Created: `arectretrue/MANEUVER_DETECTOR_PHASE4B.md`.

Modified production code, tests, database, schema, migrations, configuration, and existing reports: **none**.
