# ISS accuracy check: SGP4 element sets vs NASA's ISS ephemeris

Status 2026-12-06: **tool built and tested offline; no real NASA data was downloaded, so there are no numbers yet.**

## Why there are no numbers yet

The owner approved exactly one HTTPS GET of the official public ISS ephemeris file **from a nasa.gov host**.
- The web search found the official public distribution file only on NASA's public data bucket. The data.nasa.gov
  "ISS coordinates" datasets point to it, but the bucket is an Amazon S3 host, not a nasa.gov one:
  `https://nasa-public-data.s3.amazonaws.com/iss-coords/current/ISS_OEM/ISS.OEM_J2K_EPH.txt`.
  (The dated archive copies follow `…/iss-coords/<YYYY-MM-DD>/ISS_OEM/ISS.OEM_J2K_EPH.txt`.)
- NASA's ISS trajectory-data page, `https://spotthestation.nasa.gov/trajectory_data.cfm`, returned **404**, so
  no nasa.gov link to the file could be confirmed.
- A guessed nasa.gov path was not tried: it would spend the single approved request on an unverified URL.

**Owner action:** approve the one GET from the S3 URL above, or give a nasa.gov URL. Then run:

```
venv\Scripts\python.exe -m tools.accuracy.iss_vs_nasa --oem <path outside the repo>\ISS.OEM_J2K_EPH.txt --from-db --step-min 10 --json logs\accuracy_iss.json
```

Then paste the printed table into the "Results" section below.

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

*None yet (see above).*

## What the numbers will and will not say about radius-v3

radius-v3 = max(75 km, 2 × q99 + 8 km), where q99 is the 99th-percentile position error for an element set of
a given age.

**They will say:**
- How far SGP4 positions from public element sets were from NASA's ISS trajectory, as a function of set age.
- Whether the ISS's q99 at the ages Ephemeris accepts (≤ 14 days; "fresh" < 3 days) sits comfortably inside the
  radius radius-v3 uses. For example, if q99 at 1–2 days is a few km, `2·q99 + 8` stays at the 75 km floor.

**They will not say:**
- **It is one object.** The ISS is crewed, heavy, flies at about 410 km with high drag, and is reboosted often.
  Debris, rocket bodies, high-drag cubesats, GEO and HEO objects behave differently, so this does **not**
  calibrate radius-v3 for the catalogue.
- **The NASA file is not exact truth.** It is mostly a **prediction** that changes after each reboost or
  debris-avoidance manoeuvre, so the comparison measures the difference between two estimates. Samples after an
  unannounced manoeuvre will show large errors that belong to the manoeuvre, not to SGP4.
- **It cannot validate the radius factor.** The factor 2 and the +8 km in radius-v3 are a judgement. One
  object's q99 can show the radius is not obviously too small for the ISS, but nothing more.
- **It says nothing about collision probability.** None is computed.
