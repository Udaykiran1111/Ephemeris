# Plan V2, step B3: interpolation and single-liftoff screen (2026-11-26)

**Built:** cubic Hermite resampling to 1 s with the self-check (D3), and `POST /plan/v2/screen`. It screens a V2 trajectory at one liftoff time through the **unchanged V1 screen**.

**Not done:** no database writes and nothing persisted (that is B6). No network.

All inputs below are the labelled **SYNTHETIC** ascent (`tests/fixtures/synthetic_ascent.py`, not a real vehicle) and synthetic catalogue objects.

## 1. What a V2 screen does

1. **Checks the liftoff time**, before any database read:
   - it is UTC;
   - it lies inside the supplier's `valid_liftoff_window_utc` (edges included);
   - [L, L + duration] contains no leap second and ends before the leap-table expiry (2027-06-28);
   - L + duration is ≤ 7 days after the newest successful required-group fetch (D4). If no success is recorded, it refuses.
2. **Self-check.** Drop every other supplied state, interpolate at the dropped times from the rest, and refuse if any position misses by more than **100 m**. The refusal message names the time ("…at T+315 s… supply states closer together around that time").
3. **Resample** onto a 1-s grid by cubic Hermite in ITRF. The grid also contains every supplied time, and supplied states are kept bit-for-bit.
4. **Convert ITRF → TEME at L** (`backend/plan/frames.py`, no EOP), giving a Provided Trajectory V1.
5. **Screen with `screen_provided_trajectory`, unchanged.** That keeps the same verdict order, 14-day rule, unresolved list, cannot-be-CLEAR banner and "Not screened: N" sentence.
6. **Relabel only what differs:**
   - `launch_time_locked: false`, and the lock reason is removed;
   - `liftoff_utc` and the declared window;
   - the fixed-azimuth assumption text;
   - `frame_conversion`, which carries the computed no-EOP bound and its sentence;
   - `sampling`, which carries supplied/screened points, max supplied gap and the self-check result;
   - `label: "Planning pre-check — TLE-based screening, not operational"`;
   - `warning`: the Step 14 § 4 wording naming 18 SDS;
   - `synthetic` and "SYNTHETIC TRAJECTORY — not a real vehicle";
   - the CLEAR sentence says "screened at steps of at most 1 s, Hermite-interpolated from supplied states at most N s apart".

The endpoint needs an analyst token. It reads the catalogue in the caller's data scope (`data_scope` and `element_sources` are added, and owner responses are `private, no-store`).

## 2. Interpolation measurements

The self-check figure interpolates across gaps **twice** as long as the real ones. The "true" figure is the real 1-s grid compared with the generator's analytic state.

| Input | Supplied every | Self-check (m) | True 1-s grid error (m) | With the 100 m limit |
|---|---:|---:|---:|---|
| Synthetic ascent (smooth) | 5 s | 0.11 | 0.006 | passes |
| | 10 s | 1.66 | 0.11 | passes |
| | 15 s | **8.08** | 0.53 | passes |
| Circular Keplerian arc, 550 km | 15 s | 0.021 | 0.001 | passes |
| Synthetic + 10 m/s² acceleration jump **between** samples | 5 / 10 / 15 s | 15.6 / 48.6 / **137** | 1.7 / 15.6 / 11.9 | pass / pass / **refused** |
| Synthetic + 30 m/s² jump (staging-like) | 5 / 10 / 15 s | 46.6 / **147** / **418** | 5.2 / 46.6 / 35.9 | pass / **refused** / **refused** |
| Synthetic + 40 m/s² jump | 5 / 10 / 15 s | 62.1 / **196** / **559** | 6.9 / 62.1 / 48.0 | pass / **refused** / **refused** |
| Jump exactly **on** a sample | any | same as smooth | same as smooth | passes (Hermite is piecewise) |

**Decision for you: the 100 m self-check limit.**

- **What 100 m does today:** real 15-s files with a staging or engine-cut-off event between samples will be refused, even though the actual interpolation error there is only about 12–48 m. That is far below the no-EOP bound (about 480 m) and the 75 km radius.
- **Options:**
  1. Keep 100 m. It is strict; suppliers send ≤ 5-s states around events.
  2. Raise it to **1,000 m**. Measured cases would then all pass, and the true error stays ≲ 100 m in every case measured.
  3. Keep 100 m but test at the supplied gap rather than double it. That is less conservative, and it is not what the design specified.
- **I kept 100 m (as designed)** until you decide.

## 3. Equivalence with V1

| Test | Result |
|---|---|
| **Same states as a V1 upload.** V2 at L = 2027-01-10 14:30 UTC against a V1 file holding the converted states (JSON round trip, as a user would upload it). Four catalogues: near+far, far, far+stale, near+stale. | Identical: outcome, encounters, low-confidence list, unresolved list, banner, not-screened sentence, objects screened, freshness, radius, altitude, launch time. Statements are identical except the CLEAR sentence's sampling clause (by design). |
| **Independent conversion.** The same resampled ITRF grid converted by **astropy** (its own IERS EOP: DUT1 −0.125 s predicted for that date) into a V1 file | Same outcome and the same objects. Our TEME states differ from astropy's by **at most 56.3 m**, which is what DUT1 = −0.125 s predicts and within the stated bound (474.5 m). Close-approach distance: ours **6.423 km**, astropy-built **6.447 km** (24 m apart), both at T+765 s. |
| Verdicts on the synthetic catalogue | Near object → CLOSE_APPROACH (6.42 km). Far only → CLEAR (wording checked: no "safe", "cleared" or "go"). Far + 20-day-old object → CANNOT_SCREEN with "Cannot be CLEAR: 1 object(s)…". |
| Liftoff moves the trajectory | 10 min later, the pad's TEME position moves 245 km (0.4088 km/s × 600 s), as the Earth's rotation requires |

## 4. Tests and build

- New: `tests/test_plan_v2_screen.py`, 27 tests:
  - Hermite reproduces a cubic exactly and refuses extrapolation;
  - the grid keeps supplied states exactly;
  - self-check pass and refusal cases;
  - liftoff refusals: window, naive/non-UTC, leap-table expiry, lead limit;
  - conversion;
  - the screens and both equivalence tests;
  - the endpoint: 401 without a token, 422 for an invalid file, and 422 for liftoff outside the window *before any database read*.
- **424/424** offline tests (`logs/planv2_b3_tests.log`), and the frontend build is OK.

## 5. Not yet known (B4 measures)

The single screen uses the V1 path, which rebuilds the SGP4 objects for every sample. A 900-s trajectory at 1 s is 901 samples × every in-band object. How long that takes on the live catalogue is measured in B4. The sweep (B5) does not use that path.
