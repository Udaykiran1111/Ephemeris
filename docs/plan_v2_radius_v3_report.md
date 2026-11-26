# radius-v3: implementation, age-limit study and live before/after (2026-11-26)

Owner decision D5 = **option A**. The 14-day age limit is **unchanged**; other limits were run for this report only.

## 1. What changed

| Part | Change |
|---|---|
| Table | `backend/plan/data/radius_v3.json`, built by `tools/plan_v2/build_radius_table.py` from `logs/planv2_b8_consistency.json`. The header holds the version, date (2026-11-26), decision, method and its limits, the source snapshot (2026-11-26 16:08 UTC, READ ONLY, `tle_history_shared`, 724,562 sets, 1,771,488 pairs), and the formula. |
| Table rules | q99 = max(pair-weighted, object-weighted), made non-decreasing over age bins, so an older set never gets a smaller radius. Class cells with fewer than 20 objects fall back to the other-payloads cell of the same regime and bin (debris above 2,000 km has one object). A test checks that the committed file equals the build from the B8 log. |
| Rule | **R = max(75 km, 2 × q99 + 8 km)** by class (debris + rocket bodies / other payloads), regime (400–800, 800–2,000, > 2,000 km) and age bin (0–6 h, 6 h–1 d, 1–3, 3–7, 7–14 d). **Never below 75 km.** |
| No radius | **Station-keeping constellations and crewed stations** (STARLINK, ONEWEB, KUIPER, HULIANWANG DIGUI, QIANFAN, ISS, CSS, the same pattern as the measurement) and **any object with perigee < 400 km** are unresolved: "**manoeuvring or drag-affected: public element set cannot bound position**", followed by the cause in brackets. |
| Over 300 km | An object whose radius would exceed 300 km at the final sample is unresolved: "**screening radius would exceed 300 km: public element set cannot bound position**", followed by the element-set age. |
| Order | Unchanged. CLOSE_APPROACH (a resolved object inside its radius) → CANNOT_SCREEN (any unresolved object in band) → CLEAR. Unresolved objects are still listed as low-confidence approaches within the 75 km floor, for information only. They never set a verdict, and no radius is claimed for them. |
| Same code everywhere | `backend/plan/radius_model.py` (`RadiusModelV3`, plus `RadiusModelV2` = the previous rule, unchanged). The V1 screen (`evaluate_launch_conjunctions`), the sweep engine and the per-liftoff detail all use it, and the engine still equals the V1 path (oracle tests). Legacy simulator paths pass no model and keep the old rule. |
| In every result | `radius_model` (full label) and `radius_model_name` (`radius-v3` / `radius-v2`), `max_element_age_days`, and `unresolved_by_category` (counted over the full list; the listed rows are capped at 500). Saved screens record `provided-screen-v3 (…)`; screens saved earlier keep `provided-screen-v2 (…)`. |
| UI | The Plan tab shows both new category labels in the unresolved table. The radius row shows "≥ 75 km (radius-v3)" with the full model label on hover, and the CLOSE_APPROACH note names the model. |
| Banner | Lists only the parts that apply. Example: "Cannot be CLEAR: 26 object(s) have element sets older than 14 days; for 11 of them …; 11,847 object(s) are manoeuvring or drag-affected: public element set cannot bound position; 724 object(s): screening radius would exceed 300 km: public element set cannot bound position." The "feeds publish nothing newer" clause now appears only for stale objects. |

**Resulting radii (km)** for debris and rocket bodies / other payloads. "unres." means over 300 km, so unresolved.

| Regime | 0–6 h | 6 h–1 d | 1–3 d | 3–7 d | 7–14 d |
|---|---|---|---|---|---|
| 400–800 km | 75 / 75 | 75 / 75 | 75 / unres. (352) | 185.5 / unres. | unres. / unres. |
| 800–2,000 km | 75 / 75 | 75 / 75 | 75 / unres. | 75 / unres. | 102.7 / unres. |
| > 2,000 km | 75 / 75 | 75 / 75 | 138.6 / 138.6 | unres. / unres. | unres. / unres. |

## 2. Unresolved objects by age limit (read-only, shared scope)

The reference time is 2026-11-27 00:15 UTC, the final sample of the first liftoff of the window. Each object is counted once, in priority order:
1. does not build / unreadable epoch;
2. cannot bound position;
3. epoch after the screen;
4. older than the limit;
5. radius over 300 km;
6. resolved.

**Whole in-orbit catalogue (19,682 objects):**

| Limit | Unresolved | Debris + R/B: older / >300 km / cannot bound / resolved | Other payloads: older / >300 km / cannot bound / resolved | Station-keeping (cannot bound) |
|---|---:|---|---|---:|
| 3 d | 14,501 | 750 / 0 / 15 / 1,962 | 96 / 628 / 207 / 3,219 | 12,805 |
| 5 d | 14,194 | 443 / 0 / 15 / 2,269 | 40 / 684 / 207 / 3,219 | 12,805 |
| 7 d | 13,976 | 225 / 0 / 15 / 2,487 | 39 / 685 / 207 / 3,219 | 12,805 |
| 14 d | 13,950 | 71 / 128 / 15 / 2,513 | 33 / 691 / 207 / 3,219 | 12,805 |

**In the altitude band of the 550 km trajectory (14,831 objects):**

| Limit | Unresolved | Debris + R/B: older / >300 km / cannot bound / resolved | Other payloads: older / >300 km / cannot bound / resolved | Station-keeping |
|---|---:|---|---|---:|
| 3 d | 12,566 | 171 / 0 / 15 / 431 | 38 / 502 / 207 / 1,834 | 11,633 |
| 5 d | 12,488 | 93 / 0 / 15 / 509 | 3 / 537 / 207 / 1,834 | 11,633 |
| 7 d | 12,441 | 46 / 0 / 15 / 556 | 2 / 538 / 207 / 1,834 | 11,633 |
| 14 d | 12,441 | 16 / 30 / 15 / 556 | 2 / 538 / 207 / 1,834 | 11,633 |

**Reading this:**
- **Station-keeping objects decide the count:** 12,805 objects in the whole catalogue, 11,633 in the band.
- **Payloads are capped by radius, not by the age limit:** in 400–800 km, any payload set older than 1 day needs more than 300 km, so the age limit hardly changes the payload numbers.
- **The age limit only moves objects between categories:** for debris, a shorter limit turns objects that would be resolved (or capped above 300 km) into "older than the limit".

## 3. Live synthetic 550 km sweep: before vs after (same snapshot)

All five runs used the same catalogue snapshot: one read-only transaction, shared scope, nothing stored. 2026-11-27 00:00–02:00 UTC, 7,201 liftoff seconds, the SYNTHETIC ascent (not a real vehicle), 6 workers.

| Run | CLOSE_APPROACH | CANNOT_SCREEN | CLEAR | Unresolved (window) | Blocked intervals | Closest per second: < 10 / 10–25 / 25–radius / none |
|---|---:|---:|---:|---:|---:|---|
| **Before:** radius-v2, 14 d | 7,188 (99.8 %) | 13 | 0 | 26 | 4 | 427 / 2,195 / 4,566 / 13 |
| **After:** radius-v3, 14 d (in effect) | **6,517 (90.5 %)** | **684 (9.5 %)** | **0** | 12,597 | 52 | 162 / 972 / 5,383 / 684 |
| radius-v3, 7 d | 6,517 | 684 | 0 | 12,597 | 52 | 162 / 972 / 5,383 / 684 |
| radius-v3, 5 d | 6,507 | 694 | 0 | 12,645 | 53 | 162 / 972 / 5,373 / 694 |
| radius-v3, 3 d | 6,482 | 719 | 0 | 12,720 | 56 | 162 / 969 / 5,351 / 719 |

Unresolved by category, after (14 d): cannot bound position **11,855**, radius over 300 km **724**, older than 14 days **26**. One object can be in several categories.

**What changed and why:**
- **Fewer seconds are CLOSE_APPROACH** (7,188 → 6,517). Starlink and the other station-keeping satellites no longer block: they are unresolved now. Under v2 they provided about half of the per-second closest approaches, including the closest of all (Starlink, 1.1 km). They now appear only as low-confidence approaches.
- **CANNOT_SCREEN rises** (13 → 684). These are seconds where only unresolved objects come close.
- **CLEAR stays at 0.** With about 12,600 unresolved objects in the band, no liftoff second can be CLEAR under any of the age limits tested.
- **Older debris now blocks with a wider radius.** In 3–7 d, debris gets 185.5 km; FENGYUN 1C and IRIDIUM 33 debris now appear among the top blocking objects, at 23–149 km.
- **The age limit barely matters for this verdict mix.** 3 d vs 14 d moves 35 seconds from CLOSE_APPROACH to CANNOT_SCREEN.

**Run times** were 41–54 s per 2-h sweep in this session, against 17 s in B5. The radius-v2 run took as long (46.5 s), so this is machine load (the full test suite had just run), not radius-v3. It has not been re-measured on an idle machine.

## 4. Tests

`tests/test_radius_v3.py` (18 tests):
- **Data file:** header, method and source; the station-keeping pattern equals the measurement's; monotone; equal to the build from the B8 log (skipped when the git-ignored log is absent); known cells.
- **Rule:** never below 75 km, never above 300 km, vector equals scalar (3,000 random cases), classes, v2 unchanged.
- **V1 screens:**
  - a Starlink-named object 2 km away gives CANNOT_SCREEN, with the label and cause, listed only as low confidence;
  - CLOSE_APPROACH still wins when a resolved debris object is inside;
  - perigee < 400 km is unresolved with its cause;
  - a 2-day-old payload is unresolved at "over 300 km";
  - 5-day-old debris has a 185.5 km radius (CLOSE_APPROACH at 150 km; v2 gave CLEAR);
  - fresh debris stays 75 km (74 km in, 76 km out);
  - the age-limit parameter;
  - the wording lint.
- **Engine:** the per-liftoff detail equals the V1 path with both new categories present; v2 is still selectable.

The existing oracle, mechanics, scope, cancel and lint tests all pass unchanged.

**Suite: 482/482** offline tests (`logs/planv2_v3_tests.log`); frontend build OK.

## 5. For your review

1. **CLEAR is out of reach in LEO.** About 12,600 unresolved objects in the 550 km band (station-keeping satellites, plus payloads whose sets are over a day old) mean no LEO liftoff second can be CLEAR under radius-v3. That is the honest consequence of the decision, and the result says so in the banner. The blocked intervals and the tier strip remain informative.
2. **The age limit was not changed.** The study suggests that changing it would not change the verdict mix here (§ 3), and it would mostly relabel debris (§ 2).
3. **The station-keeping list is a name pattern.** Other manoeuvring payloads are covered only by the 300-km cap. A SATCAT- or operator-based list would be a separate step.
4. **Run time** should be re-measured on an idle machine before B7.

Stopping for review. B7 waits for your go-ahead.
