# ISS accuracy check: SGP4 element sets vs NASA's ISS ephemeris

Status 2026-12-08: **run once against NASA's public ISS ephemeris.** Results below. One object, one 15-day
file: a sanity check, not a calibration.

## The data

- **One HTTPS GET**, approved by the owner, on 2026-12-08: `https://nasa-public-data.s3.amazonaws.com/iss-coords/current/ISS_OEM/ISS.OEM_J2K_EPH.txt`
  (NASA's public data bucket). Default TLS verification, User-Agent `Ephemeris/0.3`, no retries, no redirects
  followed. HTTP 200, 717,586 bytes, sha256 `041cf2dc94f05260a41e097e34fe9244d5f6bd83f05ce7b3ef3fd47e740f465b`.
  Saved outside the repository (`D:\Downloads\ephemeris_external\iss_oem_2026-12-08\`).
- The file: CCSDS OEM 2.0, `ORIGINATOR = NASA/JSC/FOD/TOPO`, created 2026-12-07 16:49 UTC, `REF_FRAME = EME2000`,
  `TIME_SYSTEM = UTC`, 5,404 states every 4 min from **2026-12-07 14:57 to 2026-12-22 14:57 UTC**. Its comments
  list mass and drag area only; no planned manoeuvre is mentioned.
- Element sets: NORAD 25544 from `tle_history_shared` (live DB, read-only transaction; CelesTrak only). Only **two**
  sets are current inside the file's span: epoch 2026-12-06 22:32 (used for the first 35 samples) and
  **2026-12-07 21:45** (used for the other 1,766). So almost every sample is that one set propagated forward.
- Run: `python -m tools.accuracy.iss_vs_nasa --oem … --from-db --step-min 10 --json logs/accuracy_iss.json`,
  1,801 comparisons every 10 min.

## What the tool does (`tools/accuracy/iss_vs_nasa.py`)

1. **Reads the CCSDS OEM.** NASA's ISS file is `REF_FRAME = EME2000`, `TIME_SYSTEM = UTC`, in km and km/s. The
   tool refuses any other frame, time system or centre.
2. **Picks one element set per sample.** For each sample time *t* (thinned to one every `--step-min` minutes), it
   takes the ISS element set that was **current at *t***: the newest set with epoch ≤ *t*. Sets come from
   `tle_history_shared` for NORAD 25544, read in a read-only transaction. The live DB has 76 sets, from
   2026-07-27 to 2026-12-05.
3. **Propagates and converts frames.**
   - SGP4 (the `sgp4` package, as in the product) gives a position in **TEME**.
   - astropy converts it **TEME → GCRS** (via ITRS). UT1 enters both rotations and cancels, so offline IERS
     tables are enough.
   - **EME2000 is taken as GCRS.** They differ only by the constant frame bias (about 23 mas), which is
     **< 0.8 m** at the ISS's radius.
4. **Reports the difference.** The difference vector is resolved on the NASA state's **radial / along-track /
   cross-track** axes. It is binned by element-set age (0–6 h, 6–12 h, 12–24 h, 1–2 d, 2–3 d, 3–5 d, 5–7 d,
   7–14 d, > 14 d), giving the median, q95, q99 and max per bin, plus `max(75, 2·q99 + 8)` for comparison with
   radius-v3.

### Tests (`tests/test_accuracy_iss.py`, 8 tests, synthetic data, offline)
- **Frame conversion, size checked independently.** At 2026-12-05.5 the equinox direction turns by
  **0.377°**, against 0.376° expected from the general precession (50.29″/yr × 26.93 yr). The pole turns by
  **0.151°**, against 0.150° from the precession in declination (20.04″/yr).
- **Frame conversion, round trip.** TEME → GCRS → TEME returns the position within 1 mm, and the length is
  preserved, so it is a pure rotation.
- **Frame bias bound.** The EME2000 vs GCRS bias is < 0.8 m at the ISS's radius.
- **OEM handling.** The OEM writes and reads back correctly; ICRF frames and non-UTC time systems are refused.
- **Same set.** When the "truth" comes from the same set, the error is < 1 m at every age, and the ages are
  computed correctly.
- **"Current set" rule.** No set is used before its epoch; a newer set takes over at its epoch.
- **RIC and summary.** The RIC axes are tested, and the binned summary and radius formula are checked.

**End-to-end smoke run:** synthetic truth from the newest live ISS set (an OMM), with sets read from the live DB
read-only. All bins show 0.00 km, as they should. This shows the pipeline and the OMM path work; it says nothing
about accuracy.

## Results

Position difference |SGP4 − NASA| in km, by element-set age. Radial / along-track / cross-track are the q99 of
each component, on the NASA state's axes.

| Set age (h) | n | median km | q95 km | q99 km | max km | radial / along / cross q99 km | max(75, 2·q99 + 8) km |
|---|---|---|---|---|---|---|---|
| 0–6 | 30 | 0.95 | 1.41 | 1.45 | 1.47 | 0.17 / 1.45 / 0.29 | 75 |
| 6–12 | 30 | 0.67 | 1.57 | 1.68 | 1.69 | 0.23 / 1.67 / 0.32 | 75 |
| 12–24 | 95 | 0.94 | 1.52 | 1.74 | 1.84 | 0.21 / 1.73 / 0.32 | 75 |
| 24–48 | 120 | 0.59 | 1.63 | 1.93 | 2.02 | 0.25 / 1.91 / 0.47 | 75 |
| 48–72 | 120 | 1.76 | 3.32 | 3.58 | 3.61 | 0.25 / 3.53 / 0.68 | 75 |
| 72–120 | 240 | 7.65 | 12.29 | 12.88 | 13.01 | 0.31 / 12.86 / 1.11 | 75 |
| 120–168 | 240 | 20.83 | 30.71 | 31.33 | 31.76 | 0.44 / 31.31 / 1.59 | 75 |
| 168–336 | 840 | 87.78 | 155.74 | 162.36 | 164.88 | 2.25 / 162.33 / 3.12 | 333 |
| > 336 | 86 | 173.55 | 181.09 | 181.76 | 181.86 | 2.76 / 181.73 / 3.42 | 372 |

What the table shows:
- **Almost all of the difference is along-track.** Radial stays under 3 km and cross-track under 3.5 km even
  at 15 days. The along-track difference grows smoothly and roughly quadratically: about 3 km after 3 days,
  13 km after 5 days, 32 km after 7 days, 77 km after 10 days and 164 km after 14 days. That is the signature
  of a small difference in the drag (mean-motion decay) assumed by the element set and by NASA's prediction.
- **No step that would mark a reboost** appears in the daily along-track change. A small manoeuvre inside the
  file cannot be ruled out, and NASA's file would contain any planned one.
- **The first error over 75 km** is at an element-set age of **238 h (9.9 days)**, at 2026-12-17 19:43 UTC.
- Below 1 day the ISS's q99 (1.5–1.7 km) is close to the radius table's q99 for ordinary 400–800 km payloads
  in the 0–6 h bin (1.4 km). For older sets the ISS is much better than that table: 1.9–3.6 km at 1–3 days
  against 172 km, and 13–31 km at 3–7 days against 842 km.

## What this says about radius-v3

radius-v3 = max(75 km, 2 × q99 + 8 km), with q99 taken from `backend/plan/data/radius_v3.json` by class, perigee
regime and age bin.

1. **radius-v3 does not apply to the ISS at all.** Crewed stations match the station-keeping pattern
   (`ISS (`), so the ISS gets **no radius**: it is listed as unresolved ("manoeuvring or drag-affected: public
   element set cannot bound position") and never sets a verdict. This run does not change that rule.
2. **If the 75 km floor were applied to the ISS's own errors**, it would hold with a wide margin up to 7 days
   (largest error 31.8 km) and would be **exceeded from about 9.9 days**. At 7–14 days the ISS's q99 is
   **162 km, more than twice the 75 km floor**, and the formula applied to the ISS's own q99 gives 333 km. That
   is over radius-v3's 300 km cap, so such an object would be unresolved, not screened with 75 km.
3. **The table radii for ordinary LEO payloads (400–800 km perigee) cover the ISS's errors**: 75 km up to 1
   day. From 1 day on, 2 × q99 + 8 is already over the 300 km cap (352 km at 1–3 days), so such a payload is
   unresolved anyway. The ISS's errors at every age sit below the table's q99 for that class and age, except in
   the 0–6 h bin, where both are about 1.5 km and the 75 km floor dominates.

## ISS errors vs the radius-v3 radius for 400–800 km payloads (2026-12-08)

The ISS's error q99 is recomputed on radius-v3's own age bins, from the same 1,801 comparisons
(`logs/accuracy_iss.json`, the tool's linear-interpolation quantile). Each row compares it with the radius that
`backend/plan/data/radius_v3.json` gives a payload with perigee 400–800 km (the ISS's height):
R = max(75, 2 × q99 + 8) km. Radii over the 300 km cap are never applied: such an object is unresolved.

| Age bin | n | ISS q99 km | ISS max km | Payload table q99 km | Radius km | Covered | Margin (radius − ISS q99) |
|---|---|---|---|---|---|---|---|
| 0–6 h | 30 | 1.45 | 1.47 | 1.37 | 75 | **yes** | 73.5 km |
| 6 h–1 d | 125 | 1.73 | 1.84 | 18.6 | 75 | **yes** | 73.3 km |
| 1–3 d | 240 | 3.45 | 3.61 | 172.0 | 352 → over the cap: unresolved | **yes** (no radius applied) | 348.6 km before the cap |
| 3–7 d | 480 | 31.21 | 31.76 | 841.7 | 1,691 → unresolved | **yes** (no radius applied) | 1,660 km before the cap |
| 7–14 d | 840 | 162.36 | 164.88 | 2,966.0 | 5,940 → unresolved | **yes** (no radius applied) | 5,778 km before the cap |

**No bin is uncovered.** In the two bins where a 400–800 km payload is actually screened with a radius (up to
1 day), the radius is the 75 km floor and the ISS's largest error is under 2 km. From 1 day on, the table already
makes such a payload unresolved, so a too-small radius cannot occur there. No change to radius-v3 is proposed.

What it means, and its limits:
- The ISS itself is unresolved in every screen (crewed station). The comparison is only a proxy for other
  objects at that height with similar drag, and the ISS (heavy, tracked closely, high-quality sets) is probably
  among the *best*-behaved of them.
- One small warning sign: in the 0–6 h bin the ISS's q99 (1.45 km) is slightly **above** the table's payload q99
  (1.37 km). The table's q99 is therefore not a conservative bound for every object, but the 75 km floor
  covers it 50 times over.
- For debris and rocket bodies at 400–800 km (not the ISS's class) the radius is 75 km up to 3 days, 185.5 km at
  3–7 days and over the cap after that. The ISS's errors would fit inside those too (3.6 km vs 75; 31.8 km vs
  185.5).
- Comparing two forecasts, a single object and essentially a single element set cannot validate the factor 2
  or the +8 km.

## What these numbers do NOT say

- **It is one object, one file, two element sets.** The ISS is crewed, heavy, flies at about 410 km with high drag, and is reboosted often.
  Debris, rocket bodies, high-drag cubesats, GEO and HEO objects behave differently, so this does **not**
  calibrate radius-v3 for the catalogue. Almost every sample comes from one element set, so the age bins are not
  independent samples.
- **The NASA file is not exact truth.** Apart from its first ~2 hours it is a **prediction** made on
  2026-12-07, and every sample after the run date (2026-12-08) is a forecast compared with a forecast. It changes after each reboost or
  debris-avoidance manoeuvre, so the comparison measures the difference between two estimates. Samples after an
  unannounced manoeuvre will show large errors that belong to the manoeuvre, not to SGP4.
- **It cannot validate the radius factor.** The factor 2 and the +8 km in radius-v3 are a judgement. One
  object's q99 can show the radius is not obviously too small for the ISS, but nothing more.
- **It says nothing about collision probability.** None is computed.
