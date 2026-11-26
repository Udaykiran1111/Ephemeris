# Plan V2, step B8: element-set consistency table and screening-radius proposal (2026-11-26)

**For decision D5.** Nothing has changed in the screen: the radius model is still `provided-screen-v2` (75 km below about 8.6 d).

## 1. How it was measured

| Item | Value |
|---|---|
| Tool | `tools/plan_v2/tle_consistency.py`; raw results in `logs/planv2_b8_consistency.json` (git-ignored) |
| Database | One `REPEATABLE READ, READ ONLY` transaction, rolled back. `transaction_read_only = on`. Snapshot 2026-11-26 16:08 UTC. Nothing written; no network. |
| Scope | **Shared only:** view `tle_history_shared` through `data_scope.scoped_sql`. No Space-Track rows exist, and none could have been read. |
| Data | **724,562** usable element sets of **19,966** objects (all shared history since 2026-07-27, TLE and OMM). **1,771,488** pairs. 386 pairs skipped for SGP4 errors. Runtime 105 s. |
| Pairing | For each older set, the **first** newer set of the same object in each age bin: 0–6 h, 6 h–1 d, 1–3 d, 3–7 d, 7–14 d |
| Measure | Propagate the older set (SGP4) to the newer set's epoch and compare with the newer set at its epoch. The difference is reported in total and split radial / in-track / cross-track. |
| Regime | Perigee of the older set: < 400, 400–800, 800–2,000, > 2,000 km |
| Classes | **Debris and rocket bodies** (no propulsion). **Station-keeping constellations and crewed stations**, by name: STARLINK, ONEWEB, KUIPER, HULIANWANG DIGUI, QIANFAN, ISS, CSS. **Other payloads**, which may manoeuvre too. |
| Weighting | q99 is given **pair-weighted** and **object-weighted** (each object counts once per cell), because objects updated often (Starlink) dominate the pair counts |

## 2. q99 by regime and age (km)

The age is the time between the two epochs, which is how old an element set would be at screening time. "ow" means object-weighted. In-track error dominates almost everywhere.

### Debris and rocket bodies (no manoeuvres)

| Regime | 0–6 h | 6 h–1 d | 1–3 d | 3–7 d | 7–14 d |
|---|---:|---:|---:|---:|---:|
| < 400 km (drag) | 0.4 (15 objects) | 70.8 / ow 96.0 | 325 / ow 545 | 1,775 | 13,096 |
| **400–800 km** | **0.37** | **2.31** / ow 3.65 | **9.65** / ow 15.2 | **70.5** / ow 88.7 | **439** / ow 419 |
| **800–2,000 km** | **0.17** | **0.67** / ow 0.98 | **1.77** / ow 2.50 | **6.06** / ow 9.08 | **32.9** / ow 47.4 |
| > 2,000 km | one object only; not usable | | | | |

The medians (q50) for 400–800 km are 0.01, 0.13, 0.37, 1.41 and 9.46 km.

### Other payloads

| Regime | 0–6 h | 6 h–1 d | 1–3 d | 3–7 d | 7–14 d |
|---|---:|---:|---:|---:|---:|
| < 400 km | 21.3 / ow 47.5 | 82.6 / ow 330 | 510 / ow 819 | 3,484 | 7,964 |
| **400–800 km** | **1.09** / ow 1.37 | **4.89** / ow **18.6** | **60.1** / ow **172** | 467 / ow 842 | 1,910 / ow 2,966 |
| **800–2,000 km** | 0.69 / ow 2.21 | 1.52 / ow 9.46 | 28.3 / ow 787 | 160 / ow 2,964 | 485 / ow 1,603 |
| > 2,000 km (MEO/GEO/HEO) | 17.9 / ow 15.9 | 28.5 / ow 26.8 | 64.1 / ow 65.3 | 320 / ow 901 | 1,135 / ow 1,258 |

### Station-keeping constellations and crewed stations

| Regime | 0–6 h | 6 h–1 d | 1–3 d | 3–7 d | 7–14 d |
|---|---:|---:|---:|---:|---:|
| < 400 km | 18.0 | 143 / ow 185 | 873 | 7,416 | 13,192 |
| **400–800 km** | **31.5** / ow 32.6 | **124** / ow 127 | **738** / ow 741 | 7,008 | 13,262 |
| 800–2,000 km | 136 / ow 372 | 1,109 | 3,711 | 13,381 | 13,843 |

Values near 13,000 km are saturation. The two positions are on opposite sides of the orbit (about one orbit diameter apart), which means a manoeuvre, a re-phasing or an object mix-up, not ordinary prediction error.

### Pooled, all objects (what one radius for everyone would have to cover)

| Regime | 0–6 h | 6 h–1 d | 1–3 d | 3–7 d | 7–14 d |
|---|---:|---:|---:|---:|---:|
| < 400 km | 18.1 | 140 | 823 | 6,924 | 13,090 |
| 400–800 km | 27.9 | **86.3** | **581** | 5,801 | 12,867 |
| 800–2,000 km | 16.3 | 770 | 2,903 | 10,998 | 12,597 |
| > 2,000 km | 17.9 | 28.5 | 64.0 | 319 | 1,135 |

Full tables, with q50, q95, the radial/in-track/cross-track q99 and the share of pairs above 25 km and 75 km, are in the JSON.

## 3. What the table says

1. **Fresh sets of non-manoeuvring objects are far better than 75 km.**
   - Debris and rocket bodies in 400–2,000 km agree to **q99 ≤ 2.3 km** at ages up to 1 day, and ≤ 9.7 km up to 3 days.
2. **Station-keeping constellations are not bounded by any sensible radius.**
   - Already at 6 h–1 d, q99 is **124 km** in 400–800 km, which is above today's 75 km. The tail is in-track and comes from manoeuvres, orbit raising of new batches and re-phasing.
   - The public element set simply does not know where such a satellite will be after a manoeuvre.
3. **Other payloads sit in between, with a long object-weighted tail.**
   - The figures are 4.9 km (pairs) but **18.6 km** (objects) at 6 h–1 d, and 60 / 172 km at 1–3 d. Some of these payloads manoeuvre too.
4. **Below 400 km, drag dominates.** Even debris reaches 71 km at 6 h–1 d.
5. **Today's age scaling is not conservative after about 3 days.** This is separate from D5, but it changes the picture.
   - At 3–7 d the current radius is 75–90 km, while measured q99 is 70 km (debris, 400–800) and 467 km (other payloads).
   - At 7–14 d it is 98–126 km, against 439–1,910 km measured.
   - So a CLEAR verdict that rests on objects with 3–14-day-old sets is weaker than the radius suggests.

## 4. Proposal: can the radius go below 75 km for fresh element sets?

The design formula was R = k · q99(class, regime, age) + σ_traj. Two terms are added that the screen also has:
- **sampling**: at 1-s steps and up to about 15 km/s relative speed, a pass can be up to 7.5 km closer than its nearest sample;
- **frame**: the no-EOP bound, at most 0.5 km in LEO.

So:

```
R = 2 × q99(class, regime, age bin) + 8 km        (σ_traj = 0: the supplier's own error is unknown and not included)
```

Resulting radius for **fresh** sets, using the larger of the 0–6 h and 6 h–1 d cells and the **object-weighted** q99 where it is larger:

| Class, regime | q99 used (≤ 1 d) | **Radius** | Compared with 75 km | 1–3 d: q99 → radius |
|---|---:|---:|---|---:|
| Debris / rocket bodies, 400–800 km | 3.65 | **15.3 km** | **can go to about 15 km** | 15.2 → 38 km |
| Debris / rocket bodies, 800–2,000 km | 0.98 | **10.0 km** | **can go to about 10 km** | 2.5 → 13 km |
| Other payloads, 400–800 km | 18.6 | **45.3 km** | can go to about 45 km | 172 → 352 km |
| Other payloads, 800–2,000 km | 9.46 | **26.9 km** | can go to about 27 km | 787 → over 1,000 km |
| Other payloads, > 2,000 km | 28.5 | 65 km | about the same | 65 → 138 km |
| Any object < 400 km | 96–330 | 200–670 km | **no**: 75 km is already too small | — |
| Station-keeping constellations / stations, 400–2,000 km | 127–372 | 262–752 km | **no**: 75 km is already too small | — |

**Answer:**
- **Yes, for non-manoeuvring objects:** debris and rocket bodies with element sets ≤ 1 day old in 400–2,000 km could be screened at **10–15 km** instead of 75 km.
- **Partly, for other payloads:** about **27–45 km**, if the object-weighted tail is accepted as the basis.
- **No, for objects below 400 km, station-keeping constellations and crewed stations:** for those, 75 km already under-covers what the public element sets disagree by. A larger radius would not be meaningful either. They need to be labelled, for example "manoeuvring object: public element sets can be hundreds of km off after a manoeuvre; contact the operator".
- **Not yet decided: older sets.** Under this formula, a set older than about 1–3 days needs a *larger* radius than today's in almost every class. That is the case for tightening the age at which an object still counts as resolved, a separate decision.

**Options for D5:**

| Option | Rule | Effect |
|---|---|---|
| A (D5 as approved) | R = max(75 km, 2·q99 + 8 km) | Never below 75 km. Fresh debris and payloads stay at 75 km; constellations, < 400 km objects and older sets get larger radii (up to hundreds of km). Every screen blocks at least as much as today. |
| B (class tiers, allows below 75 km) | Debris/R/B 400–2,000 km at ≤ 1 d: 15 km. Other payloads 400–2,000 km at ≤ 1 d: 45 km. All others, and all sets older than 1 d: max(75 km, 2·q99 + 8 km). Constellations/stations get the manoeuvring label. | The pre-check becomes able to tell liftoff times apart. It relies on the class label (name pattern + SATCAT type), which is imperfect. |
| C | Keep the current model until a check against precise orbits exists (§ 5) | No change |

**Illustration on the live synthetic 550 km sweep** (read-only, 7,201 liftoff seconds; uniform radii only, because the class-dependent effect needs a re-run after your decision):

| Uniform radius | Liftoff seconds blocked |
|---:|---:|
| 10 km | 5.9 % |
| 15 km | 13.5 % |
| 25 km | 36.4 % |
| 45 km | 82.4 % |
| 50 km | 89.4 % |
| 75 km (today) | 99.8 % |

Of the per-second closest objects, **49.7 %** of seconds are station-keeping constellation satellites, 47.2 % other payloads, and 3.0 % debris or rocket bodies. Under option B, therefore, the constellations (75 km or more) and the payload tier (45 km) would still decide most seconds at 550 km.

## 5. Limits of this method

- **Consistency, not truth.**
  - Two successive public element sets are fitted to overlapping observations, so their errors are correlated. Agreement between them is smaller than the error of either against the real position.
  - The debris median at 1–3 d (0.37 km in 400–800 km) is smaller than the true SGP4 errors usually quoted in the literature: of the order of 1 km at epoch in LEO, growing by kilometres per day. These are orders of magnitude, not values I checked here.
  - The factor 2 on q99 is a judgement, not something this data derives.
- **The newer set has its own error at its epoch,** and the method does not measure it. It is treated as the reference.
- **Manoeuvres** are separated only by class: name patterns plus the SATCAT object type. Other payloads also manoeuvre, which their object-weighted tail shows, and some objects may be mis-typed in SATCAT.
- **Pair selection:** one pair per older set per bin (the first newer set). Frequently updated objects dominate pair-weighted figures, which is why the object-weighted ones are shown.
- **Period:** about four months of history (July–November 2026), at one level of solar activity. Drag errors below about 800 km change with solar activity.
- **Saturation:** values near 13,000 km mean "lost phase", not a prediction error that a radius could cover.
- **Not covered:**
  - the supplier's trajectory error (σ_traj = 0 above);
  - the sampling term's assumption of at most 15 km/s at 1-s steps.
- **No comparison with precise orbits.** That would be the real check: for example ILRS laser-ranging predictions or GNSS precise orbits for a few objects. It needs network access and your approval.

## 6. Decisions for you

1. **D5:** option A, B or C (section 4).
2. **Separate:** should an object count as resolved only up to a shorter element-set age than 14 days, for example 3 days, given section 3 point 5? This would change verdicts and the unresolved counts, so it needs its own decision and its own re-run.
3. **Optional:** a check against precise orbits (network, approval needed).

Nothing in the screen changes until you decide.
