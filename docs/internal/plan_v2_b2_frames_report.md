# Plan V2, step B2: frame conversion validation report (2026-11-26)

**What was built:** `backend/plan/frames.py` (ITRF ↔ TEME, SGP4's convention). It applies no Earth-orientation data at runtime (owner decision D1).

**How it was checked:** against independent references.

**Network:** none, apart from one `pip install astropy` (dev only, D2).

**Where the numbers come from:** one script that the tests also call, so the report and the tests cannot drift apart:

```
venv\Scripts\python.exe -m tools.plan_v2.validate_frames --out logs/planv2_b2_frames.json
```

**Input data:** random inputs use a fixed seed (20261126). The synthetic ascent is the labelled kinematic generator in `tests/fixtures/synthetic_ascent.py`, **not a real vehicle**.

**Tolerances:** those of `docs/internal/plan_v2_design.md` § 2.4, namely position ≤ 1 m and velocity ≤ 1 mm/s against the references, and ≤ 1 mm for round trips.

## 1. Every validation result

Positions are in **metres**. Velocities are in **mm/s**. Every row passes.

| # | Check | Reference | Samples | Position (m) | Velocity (mm/s) | Tolerance |
|---|---|---|---:|---:|---:|---|
| 1 | Vallado 2006 vector, ITRF → TEME, with the example's EOP | Published vector (Appendix C, via astropy's copy) | 1 | **0.0061** | 0.0046 | 1 m / 1 mm/s |
| 2 | Same vector, TEME → ITRF | Published vector | 1 | **0.0061** | 0.0042 | 1 m / 1 mm/s |
| 3 | 1,000 random states (0–3,000 km altitude, speeds 0–8 km/s, 2020–2025), ITRF → TEME, same EOP fed to both | astropy 8.0.3 (ERFA `gmst82`, `pom00`), bundled IERS tables, downloads off, sockets refused | 1,000 | **0.000028** | 0.073 | 1 m / 1 mm/s |
| 4 | Same states, TEME → ITRF (our inverse on astropy's output, and astropy's inverse on ours) | astropy | 1,000 | **0.000028** | 0.073 | 1 m / 1 mm/s |
| 5 | ISS, SGP4 TEME states over 6 h (fixture TLE, 2019-12-09), our TEME → ITRF | astropy, same EOP | 36 | **0.0000047** | 0.047 | 1 m / 1 mm/s |
| 6 | Round trip ITRF → TEME → ITRF, without EOP and with EOP | itself | 2,000 | **3.9 × 10⁻⁹** | 3.8 × 10⁻⁹ | 1 mm |
| 7 | GMST, our two-part formula against `sgp4.propagation.gstime` (the function SGP4 uses) | sgp4 2.27 | 2,000 dates | **0.000061** at 7,000 km (8.7 × 10⁻¹² rad) | n/a | 1 × 10⁻¹⁰ rad |
| 8 | Pad point (Cape, 28.56° N): TEME speed equals ω⊕·ρ | analytic: 408.812 m/s | 1,440 (1 day, 60 s) | n/a | 1.1 × 10⁻¹⁰ | 1 mm/s |
| 9 | Pad point: TEME velocity against the finite difference of TEME position (h = 0.5 s) | itself | 1,440 | n/a | 0.040 | 1 mm/s |
| 10 | Pad point: position after one sidereal day returns to the start | analytic sidereal day 86,164.0905 s (from the GMST82 rate) | 1 | **1.6 × 10⁻⁷** | n/a | 1 m |
| 11 | SYNTHETIC ascent: converted velocity against the finite difference of converted position (h = 0.01 s) | itself | 899 | n/a | 0.059 | 1 mm/s |
| 12 | WGS 84 geodetic → ECEF, latitude ±90°, height −0.5 to 3,000 km | astropy `EarthLocation` (WGS84) | 1,000 | **8.4 × 10⁻⁹** | n/a | 1 mm |
| 13 | Geodetic round trip (ECEF → geodetic → ECEF; height error) | itself | 1,000 | **6.2 × 10⁻⁹** (height 6.4 × 10⁻⁹) | n/a | 1 mm |
| 14 | Leap-second table (28 TAI−UTC steps, expiry 2027-06-28) | IERS `Leap_Second.dat` bundled in astropy-iers-data 0.2026.11.23 | n/a | identical | n/a | exact |

Supporting figures:

| Item | Value |
|---|---|
| astropy on the Vallado vector with **its own** IERS values (DUT1 −0.4404 s, xp −0.1406″, yp 0.3345″) instead of the example's | 0.282 m and 0.227 mm/s. This is the same order as astropy's own 30 cm test tolerance; the difference is the EOP values, not the method. |
| Vallado vector, no EOP (our D1 mode) | 261.8 m from the published vector. The computed bound for that radius (10,208 km) is 699.6 m. |

## 2. The no-EOP bound (D1): measured

All 1,000 random states were run with realistic EOP (DUT1 −0.9 to +0.9 s, polar motion ±0.4″) and again without. The difference is the error D1 accepts.

| Measure | Value |
|---|---:|
| Largest difference, all states (0–3,000 km altitude) | **576.1 m** |
| Largest difference below 900 km altitude | **462.9 m** |
| Largest ratio of difference to the computed bound | **0.94**: the bound always held |
| Computed bound at 7,000 km from the Earth's centre (about 620 km altitude) | 479.8 m |
| Computed bound at 2,000 km altitude | 574.2 m |
| Largest velocity difference | 498.7 mm/s (0.5 m/s) |

**Correction to the design doc (needs your OK).** You asked that every result state "≤ 0.5 km". That figure is true only below about 900 km altitude. At 2,000 km the worst case is about 0.57 km. What I built instead:

- `frames.no_eop_bound(max_radius_km)` computes the bound for each trajectory from its largest distance to the Earth's centre: 0.9 s × ω⊕ × r + 0.6″ × r.
- Every result will state that computed figure, for example "position error at most 480 m (computed for … 7,000 km)".

The design doc has been corrected (§ 2.3, § 2.5, the result example, D1 row). If you prefer one fixed sentence, "≤ 0.65 km below 3,000 km altitude" would be true everywhere V2 can reach today (the bound at 3,000 km is 0.64 km).

**For context only (not used at runtime):** astropy's bundled IERS-A predictions give DUT1 = −0.084 s today, −0.124 s for 2027-01-10 and −0.28 s for 2027-06-01. The actual error without EOP is therefore currently about 40–60 m at LEO distances, growing as DUT1 drifts. The stated bound is the worst case allowed by the IERS 0.9-s rule.

## 3. Findings while validating

1. **Two transcriptions of the Vallado vector differ by 9 mm.**
   - astropy's copy gives TEME y = 6127.64465**0**50 km. The value I recalled (book/paper) was 6127.64465**9**50 km.
   - Our result is 2.6 mm from astropy's value and 8.5 mm from the other. Both pass the 1 m tolerance by far.
   - The paper itself was not opened (no network). To settle it, check Appendix C of AIAA 2006-6753.
2. **The example's EOP values were recalled, not read from a document:**
   - DUT1 −0.4399619 s;
   - xp −0.140682″;
   - yp 0.333309″;
   - LOD 1.5563 ms.

   The 6-mm match is the evidence that they are right: the bound check shows that a wrong DUT1 of only 0.01 s would move the result by about 6 m (0.01 s × ω⊕ × 7,968 km). Please confirm against the source if you have it.
3. **The synthetic generator had an acceleration jump at insertion.**
   - The B1 smoothstep profile has a jump in altitude acceleration at T+540 s, so a 1-s central difference across it was off by 2.8 m/s.
   - The fix is a smootherstep (6x⁵ − 15x⁴ + 10x³), which keeps acceleration continuous, and the generator now exposes its analytic state function (`make_profile`).
   - This is a fixture change only. The B1 tests still pass, and the V2 format is unchanged. It also matters for B3, whose Hermite self-check would otherwise trip on a fixture artefact.
4. **GMST precision.**
   - Evaluating GMST82 directly carries an angle of about 6 × 10⁴ rad before the final modulo, so it rounds at about 10⁻¹¹ rad. That is 0.05 mm in position, but it showed as 7 mm/s in a 0.01-s finite difference.
   - `frames.gmst82` now drops whole turns first: the 876600·3600·T term is exactly 86,400 s per day.
   - It remains identical to `sgp4.gstime` to 8.7 × 10⁻¹² rad (row 7), and the finite difference fell to 0.059 mm/s.
5. **The leap-second table expires on 2027-06-28.**
   - The bundled IERS `Leap_Second.dat` says it expires on 28 June 2027. `frames.check_no_leap_second` refuses any span ending on or after that date, and any span containing a leap second.
   - **Consequence:** V2 conversions for liftoff windows from late June 2027 will be refused until `TAI_UTC_STEPS` and `LEAP_TABLE_EXPIRES` are updated from the next IERS Bulletin C. That is a code change, with no runtime network.
   - A test compares both constants with astropy's bundled copy, so a dependency upgrade will flag a mismatch.

## 4. What B2 built

| File | What |
|---|---|
| `backend/plan/frames.py` | `teme_from_itrf`, `itrf_from_teme` (vectorised; liftoff UTC + `t_sec`), `gmst82` (two-part JD), `polar_motion_matrix`, `EOP` / `NO_EOP`, `no_eop_bound`, `check_no_leap_second`. No astropy import (a test enforces this). |
| `tools/plan_v2/validate_frames.py` | The checks above. Each returns metres and mm/s. Sockets are refused while astropy runs. |
| `tests/test_plan_v2_frames.py` | 21 tests asserting the tolerances. The astropy checks skip with a visible reason if astropy is absent. |
| `requirements-dev.txt` | `astropy==8.0.3`, `astropy-iers-data==0.2026.11.23.0.35.53` (test-only; not in `requirements.txt`, which a test enforces) |
| `tests/fixtures/synthetic_ascent.py` | smootherstep profile + `make_profile` (finding 3) |
| `docs/internal/plan_v2_design.md` | no-EOP wording corrected (§ 2) |

Not built (B3 onward): the conversion is not yet used by any endpoint or screen.

## 5. Tests and build

- **397/397** offline tests OK (376 after B1 + 21 new), none skipped, astropy present (`logs/planv2_b2_tests.log`).
- Frontend build OK (no frontend change in B2).
- Validation run log: `logs/planv2_b2_frames.json`.
