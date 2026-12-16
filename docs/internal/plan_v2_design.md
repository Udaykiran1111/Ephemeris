# Plan V2: launch-time sliding (design, not built)

Status: **decisions D1–D9 taken by the owner on 2026-11-26** (section 8.2). B1 (V2 input) and B2 (frame conversion) are built; B3 onward wait for review. Written 2026-11-26 on branch `remediation/audit-2026-11`, after migrations 009 and 010 were applied on live.

Inputs read: `docs/internal/PLAN_AND_STATE.md` (standing rules), `docs/internal/step14_spacetrack_plan.md`, `docs/internal/step16_report.md`, `docs/internal/step9_final_report.md`, plus the current Plan code (`backend/plan/provided_screen.py`, `conjunction.py`, `models.py`, `backend/propagation.py`, migration 007).

---

## 0. Why V1 cannot slide, and what V2 changes

V1 (`ProvidedTrajectory`, `reference_frame: "TEME"`) is a list of **absolute** inertial states tied to one reference epoch. If you move it to another liftoff time, the states no longer describe a vehicle that left the pad, because the Earth (and the pad) has rotated underneath them. That is why V1 locks the launch time (`LAUNCH_TIME_LOCK_REASON`). **V1 stays exactly as it is.**

V2 takes the trajectory **relative to the rotating Earth**, with time counted from liftoff. For a vehicle that flies the same path over the ground whatever its liftoff time (a *fixed-azimuth* trajectory), that description does not depend on liftoff time. Sliding then means: choose a liftoff time L, convert every Earth-fixed state at L + t into TEME, and screen it.

**The assumption we cannot check, and must state:** the supplier's trajectory has to be valid for every liftoff time in the window. That is true for a fixed-azimuth ascent. It is **not** true when the vehicle steers to reach a fixed orbital plane, as in rendezvous with the ISS or a sun-synchronous orbit with a fixed local time of the ascending node. In those cases the real ground path changes with liftoff time. So V2 makes the supplier declare the window over which the file is valid (section 1), and the UI repeats the assumption.

### Today's baseline (what the design keeps)

| Item | Current behaviour |
|---|---|
| Verdict order | CLOSE_APPROACH (resolved object inside radius) → CANNOT_SCREEN (any unresolved object in band, or the screen failed) → CLEAR |
| CLEAR wording | "No qualifying encounter in the available catalogue at this sampling resolution" |
| Unresolved | > 14 d, epoch after the screen, unreadable epoch, or does not propagate. They are screened and listed as low confidence, and they never set the verdict on their own. |
| Not-screened sentence | `no_elements_sentence(n)`: "Not screened: N catalogued object(s) not decayed by the launch time have no element set in Ephemeris…" |
| Radius | `max(50 km, 25 km × age_factor(age)) × 1.5` (the "provided" multiplier). That is **75 km** for element sets younger than about 8.6 d, rising to about 126 km at 14 d. Recorded as "75 km gate" in `SCREENING_MODEL`. |
| Sampling | Only the supplied states (≤ 15 s apart), no interpolation |
| Propagation | `propagate_positions_vectorized` rebuilds a `SatrecArray` from the records **at every sample**, for every in-band object |
| Data scope | Shared/owner (`backend/data_scope.py`). A screen that read any Space-Track-only set is `owner`: 404 for everyone else and not exportable. |
| Storage | `plan_trajectories.reference_frame CHECK (= 'TEME')`, `source_format IN ('OEM','PROVIDED_JSON')` |

---

## 1. Input: Provided Trajectory V2 JSON

A new, separate model, `ProvidedTrajectoryV2`. The V1 model, endpoint and OEM path are unchanged. V2 is recognised by its `format` field. A V2 file sent to a V1 endpoint, or the reverse, is rejected with a message naming the right endpoint.

```json
{
  "format": "ephemeris.provided-trajectory.v2",
  "reference_frame": "ITRF",
  "time_convention": "seconds_since_liftoff",
  "position_units": "km",
  "velocity_units": "km/s",
  "launch_site": { "lat_deg": 28.5618, "lon_deg": -80.5772, "alt_m": 3.0, "datum": "WGS84" },
  "valid_liftoff_window_utc": { "start": "2027-01-10T14:00:00Z", "end": "2027-01-10T16:00:00Z" },
  "trajectory_kind": "fixed_azimuth",
  "source": { "producer": "…", "generated_at": "…", "description": "…", "synthetic": false },
  "points": [
    { "t_sec": 0.0,  "pos_ecef_km": [918.2, -5534.1, 3023.9], "vel_ecef_kms": [0.0, 0.0, 0.0] },
    { "t_sec": 1.0,  "pos_ecef_km": [ … ], "vel_ecef_kms": [ … ] }
  ]
}
```

### Field rules (all enforced; errors reported together, capped at 50, as for OEM)

| Field | Rule |
|---|---|
| `reference_frame` | Exactly `"ITRF"`. WGS 84 (G2139) agrees with ITRF2014 at the centimetre level, which is far below everything else here, so `"WGS84_ECEF"` is accepted as an alias and stored as `"ITRF"`. Anything else (`ECEF` without a realisation, `ECI`, `TEME`, `GCRF`, `J2000`) is rejected, not converted. |
| Velocities | Must be **Earth-relative**, meaning the time derivative in the rotating frame. The pad state has a velocity of about 0. |
| `time_convention` | Exactly `"seconds_since_liftoff"`. `t_sec` starts at 0 and strictly increases. |
| Sampling | Gap ≤ 15 s, the same as V1. With interpolation (section 3.3), the supplied gap may stay at 15 s. |
| Duration | Last `t_sec` ≤ **3,600 s** (open decision D4). Ascent to orbit insertion is typically 8–20 min. Longer files are rejected rather than truncated. |
| `launch_site` | WGS 84 geodetic. **Consistency checks**: point 0 must be within **1 km** of the site converted to ECEF, and \|v₀\| must be < **0.1 km/s**. |
| `valid_liftoff_window_utc` | **Required**, with `end > start` and length ≤ the sweep limit. The sweep never goes outside it. It is the supplier's statement that the Earth-fixed path holds for every liftoff time in the window. |
| `trajectory_kind` | Must be `"fixed_azimuth"` in V2.0. Any other value is rejected, and the message explains why: plane-targeted ascents change with liftoff time. |
| `source.synthetic` | Required boolean. If it is `true`, every result shows "SYNTHETIC TRAJECTORY" in the verdict header and in saved records. |
| Magnitudes | \|r\| between 6,300 and 100,000 km. \|v\| ≤ 12 km/s (Earth-relative). Altitude at t = 0 is between −0.5 and +5 km. |

The two consistency checks catch the most likely mislabel: an inertial file labelled `ITRF`. Its t = 0 velocity would be about 0.41 km/s at Cape Canaveral, because the pad moves with the Earth's rotation, so the \|v₀\| check refuses it.

**Storage.** Migration **011** (to be written later, shown, scratch-tested and preceded by a dump):

- `plan_trajectories`:
  - adds `'PROVIDED_V2_JSON'` to `source_format`;
  - allows `reference_frame IN ('TEME','ITRF')`;
  - makes `reference_epoch_utc` nullable, but only for V2 rows, via a CHECK. A V2 file has no single epoch; its window is stored in `normalized`.
- Immutability is unchanged: the 007 trigger still blocks UPDATE, DELETE and TRUNCATE.

---

## 2. Frame conversion: ITRF → TEME at liftoff time L

### 2.1 The chain

The convention is SGP4's own TEME (Vallado et al. 2006, *Revisiting Spacetrack Report #3*, AIAA 2006-6753, section on TEME). TEME and the pseudo-Earth-fixed frame (PEF) differ only by a rotation about z through GMST (IAU-82). The catalogue positions come out of SGP4 in exactly that TEME, so matching that convention matters more than matching any modern frame.

For a sample at absolute time τ = L + t:

```
r_PEF  = Wᵀ(xp, yp) · r_ITRF                      polar motion (two small rotations)
v_PEF  = Wᵀ(xp, yp) · v_ITRF
θ      = GMST82(UT1(τ))                           sgp4's own gstime() formula
r_TEME = R3(−θ) · r_PEF
v_TEME = R3(−θ) · (v_PEF + ω⊕ × r_PEF)            ω⊕ = 7.292115146706979e-5 rad/s (with LOD term optional)
```

### 2.2 What is needed

| Input | Why | Size of the effect if ignored |
|---|---|---|
| **UT1 − UTC (DUT1)** | GMST is a function of UT1, not UTC | \|DUT1\| ≤ 0.9 s, so the rotation error is ≤ 0.9 s × ω⊕ × r. That is **≤ 0.45 km** at LEO radius (7,000 km) and ≤ 0.42 km at the pad. |
| **Polar motion** xp, yp | Rotates ITRF into PEF | ≤ about 0.5″, so ≤ about **15 m** at LEO radius |
| **UTC → UT1, leap seconds** | `t_sec` is elapsed SI seconds; L is UTC | A leap second inside [L, L + duration] would shift later samples by 1 s. Bulletin C is checked at build time; if a leap second falls inside the window plus duration, the request is refused, not guessed. |
| Precession and nutation | **Not needed.** TEME is defined so that PEF → TEME is a single GMST rotation. That is SGP4's convention, and the catalogue is in it. | none |
| Excess length of day | Changes ω⊕ by about 1e-8 relative | ≤ mm/s in velocity; ignored and stated |

### 2.3 Which code

**Runtime: our own small module** (`backend/plan/frames.py`, about 60 lines of NumPy) using `sgp4.propagation.gstime`. That is the same GMST function the SGP4 library uses, so our TEME and the catalogue's TEME share one definition. There is no new runtime dependency, and the module is vectorised over all samples.

**EOP source (open decision D1):**

- **Option A, no EOP. Chosen (D1).** DUT1 = 0, xp = yp = 0. The bound is 0.9 s × ω⊕ × r plus 0.6″ × r, where r is the trajectory's largest distance from the Earth's centre. It is **about 0.48 km at r = 7,000 km (about 620 km altitude) and 0.57 km at 2,000 km altitude.** **Every V2 result states the computed bound** (`frames.no_eop_bound`). *Correction found in B2:* the earlier wording "≤ 0.5 km in LEO" holds only below about 900 km altitude; see `docs/internal/plan_v2_b2_frames_report.md`.
- **Option B (not chosen), one approved download of IERS `finals2000A.all` (Bulletin A, including predictions).**
  - Stored under `data/raw/iers/` and recorded in `ingestion_runs` like any other fetch.
  - Refreshed weekly by the scheduler, only after separate approval.
  - Predictions are good to milliseconds a few weeks ahead, so the conversion error drops to **< 1 m**.
  - If the table does not cover τ, Option A's bound is used and stated in the result. It never fails silently.

**Not at runtime:** astropy or skyfield. Astropy would download IERS tables by itself (a network request we have not approved) and adds a large dependency. It is used **only as an offline, dev-only reference** in tests (D2, approved), with `iers.conf.auto_download = False` and its bundled IERS-B table. It is pinned in `requirements-dev.txt`, never in `requirements.txt`.

### 2.4 Independent validation

| Check | Reference | Tolerance |
|---|---|---|
| **Published test vector** | Vallado 2006, the ITRF ↔ TEME worked example (2004-04-06 07:51:28.386 UTC, with the paper's xp, yp and DUT1). Done in B2: the state vectors were transcribed from astropy's copy of the paper's Appendix C example (the paper itself was not opened, no network), and the example's EOP values were recalled from Vallado's Example 3-15; the 6-mm match is the evidence they are right (`docs/internal/plan_v2_b2_frames_report.md`). | position ≤ **1 m**, velocity ≤ **1 mm/s** |
| **Second implementation** | astropy `ITRS → TEME` (dev-only, offline, bundled IERS-B), 1,000 random states between 0 and 3,000 km altitude, with times spread over 2020–2026 | ≤ **1 m** and ≤ 1 mm/s with the same EOP fed to both |
| **Round trip** | ITRF → TEME → ITRF | ≤ 1 mm |
| **Physical sanity** | A point fixed on the pad: its TEME speed must equal ω⊕ × r × cos φ (about 0.408 km/s at Cape Canaveral) and turn through 360° in one sidereal day | ≤ 1 mm/s; ≤ 1 m after 1 day |
| **SGP4 consistency** | ISS element set propagated by SGP4 in TEME, then TEME → ITRF by our inverse, compared with astropy's ITRS for the same TEME state | ≤ 1 m |
| **No-EOP bound** | The same vectors with DUT1 = 0 and xp = yp = 0 | difference ≤ the computed bound (0.9 s × ω⊕ × r + 15 m) |

### 2.5 What accuracy we can honestly claim

- **The conversion:** < 1 m with EOP (Option B, not chosen). Without EOP (Option A, chosen) it is within the computed bound: about 0.48 km at 7,000 km from the Earth's centre, 0.57 km at 2,000 km altitude. Both are verified against the references above (B2: measured worst case 94 % of the bound).
- **The conversion is not the limiting error, by a wide margin.**
  - SGP4 catalogue positions carry errors of the order of 1 km at epoch, growing by kilometres per day in LEO, and more for low-perigee debris. These are literature orders of magnitude; section 4 replaces them with our own measured numbers.
  - The supplier's trajectory has dispersions we know nothing about.
  - Sampling can miss a fast pass (section 3.3).
- **So the result claims only "inside / not inside the screening radius" at the stated sampling.** It never claims a miss distance accuracy. Miss distances are shown in km with one decimal, labelled "sampled, TLE-based".

---

## 3. Window sweep

### 3.1 Key observation: work in the Earth-fixed frame

At absolute time τ, every liftoff L whose sample t = τ − L lies inside the trajectory places the vehicle at the same **Earth-fixed** point r_ITRF(t). The trajectory is one fixed curve in the rotating frame, whatever the liftoff time.

So instead of converting the trajectory once per liftoff, we convert the **objects** into PEF/ITRF once per τ, and test them against the one fixed curve:

```
for each absolute time τ on a 1-s grid from W_start to W_end + D:     (D = trajectory duration)
    objects_TEME(τ)  ← SGP4 for all in-band objects (cached SatrecArray, built once)
    objects_ITRF(τ)  ← inverse of section 2.1 (one rotation matrix per τ)
    near             ← objects within the trajectory's bounding sphere + R_max     (cheap vector test)
    pairs            ← KD-tree over the trajectory's Earth-fixed points (built once):
                        query_ball_point(near, R_max)                 → (object, sample t)
    for each pair: L = τ − t; if L on the liftoff grid and inside the window and
                    distance ≤ R(object age at τ):  record hit(L, object, t, distance)
```

R_max is the largest radius any object can get (section 4). Every candidate is then checked against its own age-scaled radius. Relative velocity is computed only for hits, from the SGP4 velocity and the converted trajectory velocity.

**Consequences:**

- **Cost depends on (window + duration), not on the number of liftoff times.** A 1-s liftoff step costs the same as a 60-s step, because the same τ grid is needed either way. The step changes only the size of the result.
- **The trajectory never needs to be converted per liftoff** for the sweep. The single-liftoff screen (build step B3) does convert it, which gives an independent oracle for testing: the sweep at L must equal the single screen at L.
- The SGP4 objects are built **once per sweep**, not once per sample as today.

### 3.2 Liftoff step and window limits (open decision D4)

| Parameter | Proposed |
|---|---|
| Liftoff grid | **1 s** internally. Results are reported as intervals at 1-s resolution. |
| Window length | ≤ **6 h** by default (D4), always also ≤ the declared `valid_liftoff_window_utc`. **Configurable per deployment** with `EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS` (accepted 0.5–24; anything else falls back to 6 and is logged). A small deployment (2 cores) should set it lower; B4 recommends the value from measurements. |
| Lead time | The window must end ≤ **7 days** after the newest successful `active` fetch. Further out, the 14-day rule leaves nothing useful, and the result would mostly be a forecast of stale data. |
| Trajectory duration | ≤ 3,600 s (section 1) |
| Concurrency | One sweep at a time for the whole API, with a queue of 1. Analyst token required (as for every `/plan` route). Cancellable. Worker processes set by `EPHEMERIS_PLAN_V2_WORKERS` (default: cores − 2, minimum 1). |

### 3.3 Sampling inside the trajectory (open decision D3)

The supplied gap may be up to 15 s. Relative speeds between an ascending vehicle and a LEO object reach about 15 km/s, so an object can cross the 150-km-wide radius sphere **between two samples** and never be seen. This is already true of V1 today, and the V1 CLEAR wording ("at this sampling resolution") is the honest description of it.

V2 proposal:

- **Interpolation.** Cubic Hermite interpolation in ITRF (positions and velocities are both supplied) onto a **1-s grid** before the sweep.
- **Self-check.** Drop every other supplied point, interpolate, and compare at the dropped points. The file is refused for sweeping if the error exceeds **100 m** (the threshold is to be confirmed in B3 on the synthetic ascent and on an analytic Keplerian arc). Phases like staging transients or engine cut-off events are where this check will bite.
- **What 1 s buys.** At 1 s and 15 km/s, consecutive samples are 15 km apart. Any pass with a true closest approach below about **74.6 km** (√(75² − 7.5²)) then has at least one sample inside a 75-km radius. The result statement names the step: "screened at 1-s steps, Hermite-interpolated from supplied states ≤ 15 s apart".

If the owner prefers no interpolation (V1's principle), the alternative is to **require 1-s sampling in V2 files**. The same guarantee then holds without our interpolating anything.

### 3.4 Cost estimate (measured in B4: see `docs/internal/plan_v2_b4_report.md`)

> **B4 measured (2026-11-26):** SGP4 0.20 µs per object-time (estimate below: 1–2 µs). 2-h window, 14,831 objects: 12.8 s on 10 workers, 19.9 s on 2 performance cores, 40.5 s on 2 efficiency cores; 6 h: 39.4 s on 10 workers. Worker working set 163 MB each; set `OPENBLAS_NUM_THREADS=1`. The estimates below are kept for comparison; the proposed final limits are in the B4 report § 7.

Assumptions:
- in-band objects N = 20,000 (shared scope; the LEO band today has about 13–15k after the altitude prefilter);
- owner scope with Space-Track up to N = 30,000;
- window W = 2 h, trajectory duration D = 15 min, so (W + D) = 8,100 τ steps;
- 12 cores on this machine.

| Item | Estimate |
|---|---|
| SGP4 calls | N × (W + D) = 20,000 × 8,100 = **1.6 × 10⁸**. The `SatrecArray` C++ path runs about 1–2 µs per object-time (estimate), so **160–320 s on one core**. |
| Rotation, bounding-sphere filter, KD-tree query | Small compared with SGP4. Each τ needs one 3×3 rotation over N vectors (about 20k × 9 flops), and only a few thousand objects survive the bounding-sphere test. |
| Wall time, 10 worker processes over τ blocks | **About 20–40 s for 2 h**; about 1–2 min for 6 h. Owner scope (N = 30k) costs about 1.5× that. |
| Memory | τ is processed in blocks of 60 s: (N × 60 × 3 doubles) ≈ 29 MB of positions, plus the same for velocities, per worker. The SatrecArray is about 20–30 MB per worker. Peak is **≤ 1 GB** across 10 workers. **No N × T array is ever held whole:** at 2 h × 20k objects it would be 1.9 GB in float32. |
| Result size | Hits only. Even a busy window holds tens of thousands of (L, object) hits, stored as intervals: kilobytes to a few MB. |

**Smaller machine (owner addition): 2 cores, 12 GB RAM, workers = 2.** Same assumptions, estimates only:

| Window | SGP4 calls (N = 20k) | Estimated wall time | Peak memory |
|---|---:|---:|---:|
| 2 h (+ 15 min trajectory) | 1.6 × 10⁸ | **about 1.5–3 min** (half of the 160–320 s single-core figure, plus overhead) | about 0.3 GB (2 workers × about 90 MB + the API) |
| 6 h (+ 15 min) | 4.5 × 10⁸ | **about 4–8 min** | about 0.3 GB |

B4 reports **both** estimated and measured times for this machine (12 cores) and for a 2-core, 12 GB configuration (workers = 2). The 2-core run is measured on this machine with the worker pool limited to 2 processes and CPU affinity pinned to 2 cores, which is stated as an approximation of a real 2-core host. B4 then recommends a default `EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS` for each.

**Budget to adopt after B4 measures it.**
- 2 h of window must finish in ≤ 60 s and ≤ 1 GB.
- If measured numbers miss this, the step stops and reports them before anything is tuned.
- One tuning option would be a coarse broad phase at 10-s τ steps with a radius inflated by 8 km/s × 5 s. It is safe because no object can enter the radius between coarse steps without being inside the inflated radius at one of them. It is not built unless needed.

### 3.5 Caching

| Cache | Key | Lifetime |
|---|---|---|
| `SatrecArray` + record metadata for one sweep | (scope, catalogue snapshot id = newest `ingestion_runs` ids used) | Within one sweep only. Rebuilding it costs about 1–3 s, which is negligible next to the sweep. |
| Object positions on the τ grid | **Not cached across requests.** They would be large (see memory), and two sweeps rarely share τ. A second sweep over the same window and catalogue snapshot is served from the **stored result** instead. | — |
| Sweep result | (trajectory sha256, window, step, radius model version, catalogue snapshot, **scope**) | Persisted (migration 011, section 1). Scope is part of the key, so a shared request is never served an owner result. This matches the Step 16 per-scope caches. |

### 3.6 What the result looks like

```json
{
  "label": "Planning pre-check — TLE-based screening, not operational",
  "warning": "<18 SDS wording from docs/internal/step14_spacetrack_plan.md §4>",
  "trajectory_sha256": "…", "synthetic": false,
  "window_utc": {"start": "…", "end": "…"}, "liftoff_step_s": 1, "screen_step_s": 1,
  "frame_conversion": {"eop": "none", "position_bound_m": 480, "statement": "…"},
  "radius_model": "radius-v3 (floor 75 km; age term …)",
  "data_scope": "shared", "element_sources": {"celestrak": 19480},
  "window_outcome": "CANNOT_SCREEN",
  "window_statement": "Screened 7,200 liftoff times (1-s steps). Approaches inside the screening radius by objects with element sets ≤ 14 days old block 3 interval(s), 4 min 12 s in total. Cannot be CLEAR: 24 object(s) are unresolved.",
  "blocked_intervals": [
    {"start": "…14:21:07Z", "end": "…14:23:40Z", "duration_s": 154,
     "objects": [{"norad_id": 12345, "name": "…", "min_miss_km": 31.4, "at_t_sec": 412,
                  "at_liftoff": "…14:22:18Z", "rel_speed_km_s": 9.8, "element_age_days": 1.2,
                  "radius_km": 75.0}]}
  ],
  "low_confidence_intervals": [ /* same shape, unresolved objects only; never blocking */ ],
  "unresolved_banner": "Cannot be CLEAR: …",          // unchanged function
  "unresolved": [ … ], "unresolved_total": 24,       // unchanged
  "not_screened_note": "Not screened: 15,816 …",     // unchanged function
  "per_liftoff": "on request: GET …/sweeps/{id}/at/{liftoff} returns the V1-shaped result for one L"
}
```

**Per-liftoff verdict (the same order as V1):**

1. **CLOSE_APPROACH** at L if any resolved object is inside its radius for some sample.
2. **CANNOT_SCREEN** if not, but any object in band is unresolved, or the screen failed at that L.
3. **CLEAR** only when no object is unresolved and none is inside the radius.

**Blocked interval.** A maximal run of consecutive liftoff seconds with CLOSE_APPROACH. It lists every object that causes it, each with its smallest sampled miss over the interval.

**What is never produced:**
- the words "safe", "go", "cleared", "launch window open";
- a green-for-go colour;
- a probability of collision.

The intervals between blocked intervals are called **"no approach inside the screening radius by resolved objects"**, and whenever unresolved objects exist they carry the cannot-be-CLEAR banner beside them.

---

## 4. Screening radius

> **Adopted 2026-11-26 (D5 = option A): radius-v3.** R = max(75 km, 2 × q99(class, regime, age bin) + 8 km), from the versioned table `backend/plan/data/radius_v3.json` (B8 consistency run). Never below 75 km. Station-keeping constellations / crewed stations and perigee < 400 km are unresolved ("manoeuvring or drag-affected: public element set cannot bound position"), as are objects whose radius would exceed 300 km. Every result names its radius model. Implementation and live before/after: `docs/internal/plan_v2_radius_v3_report.md`. The text below is the original proposal.

### 4.1 Proposal: keep 75 km as a floor gate, make only the age term empirical

```
R(object, τ) = max( 75 km ,  k × q99(regime, age) + σ_traj )
```

- **75 km floor.** Exactly today's effective value for element sets younger than about 8.6 d. A fresh object is therefore never screened with a smaller radius than today, and V1 results stay comparable.
- **q99(regime, age).** The 99th percentile of SGP4 position error, from **our own measured table** (4.2), by orbital regime (perigee < 400 km, 400–800, 800–2,000, > 2,000 km) and age bin (0–1, 1–3, 3–7, 7–14 d).
- **k = 2.** A safety factor on the percentile; it must be justified by the validation in 4.3.
- **σ_traj.** A term for the supplier trajectory's own uncertainty. V2.0 has no way to know it: it is 0, and the existing "provided" ×1.5 margin stays inside the floor. A future field `position_sigma_km` in V2 files could feed it (D5).
- **The radius only grows with age, never shrinks below 75 km.** Element sets older than 14 d stay unresolved (rule unchanged). The radius applies to them only for the low-confidence list.
- **Versioning.** The model gets a new version string, `radius-v3`. Each stored result records which model produced it, so older screens stay readable.

**Why not replace the floor?** A pure age-scaled radius would shrink below 75 km for fresh element sets. That would make the pre-check *less* conservative than today on the strength of statistics we have not validated. The case for a smaller radius can be made later, with evidence.

### 4.2 How q99 is measured (read-only, no network)

This is the standard TLE-consistency method. For each object with consecutive element sets in `tle_history_shared` (698k rows on live):

1. Propagate the older set to the epoch of a newer one, 0–14 d apart.
2. Take the position difference against the newer set at that epoch.
3. Compute percentiles by regime and age bin.

**Honest limits of this method:**
- **It measures consistency, not truth.** Errors common to both sets are invisible, so it underestimates true error.
- **The newer set has its own error at epoch.** The literature puts it at about 1 km in LEO.
- **Manoeuvring objects inflate the tail.** Starlink is the main example. They are reported separately, not removed silently.

The analysis is run on the **shared** scope only. A shared constant must not be derived from Space-Track-only data, because the derived number would then be "analysis of data" leaving the owner's machine (transfer clause, Step 14 § 1.1). D6 asks whether the owner wants an owner-only cross-check.

### 4.3 Validation against known cases

| Case | What it shows | Data |
|---|---|---|
| **Gate mechanics** (synthetic) | An injected object at known miss distances 10, 50, 74.9, 75.1 and 100 km is reported inside or outside exactly as expected, at the expected L and t | Synthetic, offline |
| **Consistency table** | q99 per regime and age; the share of pairs whose error exceeds R. That share should be < 1 % below 14 d by construction; it is reported, not assumed. | `tle_history_shared`, read-only |
| **Iridium 33 / Cosmos 2251** (2009-02-10 16:56 UTC, about 790 km) | Whether the last element sets **before** the collision put both objects inside R of each other at the collision time. Run only if `tle_history` holds 2009 sets; otherwise the case is listed as "not available without historical data" (CelesTrak history or Space-Track `gp_history` would need a separate approval). | DB, if present |
| **Public close approaches** | CelesTrak SOCRATES lists TLE-based close approaches. A cross-check of objects we flag against its list for the same day would be a **comparison, not ground truth**, and needs one approved request. | Optional, approval |

**What we cannot validate:** that 75 km (or any radius) is *adequate* for a real launch collision-avoidance decision. There is no public ground truth for launch COLA. The doc and UI say so. The result is a planning pre-check, and operators contact 18 SDS (section 6).

**Wording is unchanged:** "inside the screening radius", "no approach inside the screening radius", never "safe".

---

## 5. Unresolved objects and "not screened: N": unchanged

| Item | V2 behaviour |
|---|---|
| Unresolved categories | Same four, same 14-day rule, computed by the same code. Age is evaluated at the **end of the window plus duration**, so the oldest sample decides, and every liftoff gets the same list. |
| Banner | `cannot_be_clear_banner()` unchanged, shown once for the whole window |
| Low-confidence approaches | Same rule (never set the verdict on their own), shown as a separate interval row |
| `no_elements_sentence(n)` | Unchanged text. `n` is computed at the window start, so an object decayed before the window starts is not counted. |
| Scope | Unchanged. The result carries `data_scope` and `element_sources`. An `owner` sweep returns 404 to everyone else, export is refused with the agreement text, and it is never sent to the assistant or an LLM. |

Today's live state leaves 24 objects unresolved at 550 km and 72 at 3,000 km. With that, **every LEO window will read CANNOT_SCREEN** with blocked intervals shown. That is the honest result, and section 8 lists it as a risk to expectations.

---

## 6. UI

The Plan tab gets an input toggle: **"Locked time (V1 TEME / OEM)"** or **"Sliding window (V2 Earth-fixed)"**. V1 and OEM screens look and behave exactly as today.

```
┌ Plan ───────────────────────────────────────────────────────────────────────────────┐
│ ⚠ Not for conjunction assessment. Ephemeris screens against public general-        │
│   perturbations element sets (TLE/OMM)… operators should contact the 18th Space    │
│   Defense Squadron (18 SDS) through Space-Track.org… Not for safety-of-life use.   │
│                                                                                     │
│ PLANNING PRE-CHECK · TLE-based screening, not operational                           │
│ Input: ( ) Locked time (V1 TEME / OEM)   (•) Sliding window (V2 Earth-fixed)        │
│ File: ascent_v2.json   sha256 3f9a…  ✓ valid · 912 s · 1-s grid after interpolation │
│ Site 28.5618° N, 80.5772° W (point 0 is 12 m from the site) · fixed azimuth         │
│ Supplier says valid for liftoff 14:00–16:00 UTC (Jan 10)                            │
│                                                                                     │
│ Liftoff window  [14:00:00] → [16:00:00] UTC   (19:30–21:30 IST)   step 1 s          │
│ Assumes the vehicle flies the same ground path at every liftoff time in the window. │
│ [ Run sweep ]   ▓▓▓▓▓▓▓▓░░░░ 61 % (4,930 / 8,100 time steps)   [Cancel]             │
├─────────────────────────────────────────────────────────────────────────────────────┤
│ ⚠ Not for conjunction assessment … 18 SDS … (repeated above every result)           │
│ CANNOT_SCREEN for the whole window: 24 object(s) unresolved  [show list ▾]          │
│                                                                                     │
│ 14:00     14:20     14:40     15:00     15:20     15:40     16:00                    │
│ |─────────|──▒▒▒────|─────────|───────▒─|─────────|────▒▒───|  approaches (resolved) │
│ |─────────|─────────|──░──────|─────────|─────────|─────────|  low confidence (stale)│
│  ▒ = inside screening radius (labelled on hover/focus; pattern, not only colour)    │
│  ─ = no approach inside screening radius by resolved objects                        │
│                                                                                     │
│ Blocked intervals                                                                   │
│  14:21:07–14:23:40 (2 min 34 s)  COSMOS 2251 DEB (NORAD 34…)  31.4 km at T+412 s,   │
│                                   element set 1.2 d old, radius 75 km               │
│  …                                                                                  │
│ Liftoff time inspector: [14:22:18] → V1-style result for that liftoff               │
│ Not screened: 15,816 catalogued object(s) … have no element set in Ephemeris …      │
│ Screened at 1-s steps (Hermite-interpolated); frame conversion without EOP          │
│ (≤ 480 m here); radius-v3; catalogue as of 2026-11-26 06:25 UTC.                    │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

### Rules

- **The 18 SDS warning.**
  - It is fixed at the top, cannot be dismissed, and is in body text.
  - It is repeated directly above every result, so a screenshot carries it.
  - It is stored with the result as `warning_text` and printed on the PDF's first page plus a footer line.
  - It is the Step 14 § 4 wording, unchanged.
- **The "Planning pre-check" label** appears in the header of the input and of every result.
- **Colours.**
  - Blocked intervals use the existing severity palette **with a hatch pattern and a text label**. Colour is never the only cue.
  - Intervals with no approach use a neutral tone. **Green is not used.**
- **Times.** Shown in UTC, with IST (the browser's local zone) in a secondary label. Tabular numerals.
- **Inputs are constrained.**
  - The window inputs cannot leave `valid_liftoff_window_utc`, the 6-h limit or the 7-day lead limit. Each limit shows a one-line reason.
  - The step is fixed at 1 s in V2.0, so the step field is shown read-only.
- **Owner scope.**
  - The "Includes Space-Track data: owner only" badge is shown.
  - The export button is replaced by the refusal text (Step 16 behaviour).
- **Synthetic input.** A "SYNTHETIC TRAJECTORY" header shows on every view of a synthetic run.
- **Nothing on the globe in V2.0.** Drawing the swept ground path on the globe is a parked item, because it would need its own performance check.

### 6.1 Window strip with distance tiers (B7 design, owner request 2026-11-26)

**Data source:** the sweep summary's `closest_approach_per_second`. For each liftoff second it holds the closest sampled approach (km) by a **resolved** object inside its radius, plus that object's NORAD id. Unresolved (low-confidence) objects never feed it; they have their own row. It also holds tier counts.

**Tiers inside the radius, one cell per liftoff second:**

| Tier | Closest approach | Pattern (density carries the meaning) | Text label (legend, tooltip, screen reader) |
|---|---|---|---|
| A | < 10 km | dense cross-hatch, 2 px spacing | "inside radius: under 10 km" |
| B | 10–25 km | diagonal hatch, 4 px spacing | "inside radius: 10–25 km" |
| C | 25 km to the radius (75 km for fresh sets, wider for older) | sparse diagonal hatch, 8 px spacing | "inside radius: 25 km to radius" |
| — | No resolved object inside the radius, but unresolved objects in band | dotted outline, no fill | "cannot be CLEAR: unresolved objects" |
| — | CLEAR | plain neutral slate, no pattern | "no qualifying encounter at this sampling resolution" |

**Rules:**
- **Colour is secondary, and never green.** Tiers A–C use the alert palette's warm tones as an extra cue: A `#e66767`, B `#ec835a`, C a desaturated sand. Every meaning is also carried by the hatch density and the text. The object-type coral `#ff8fab` (§ 7 of PLAN_AND_STATE) is not used here. CLEAR is neutral slate.
- **Words:** never "safe", "cleared", "go", "no-go" or "window open". The legend title is "Closest approach inside the screening radius, per liftoff second".
- **Rows:**
  1. the tier strip;
  2. a separate **low-confidence** row (sparse dots, labelled "stale elements – low confidence; never blocking");
  3. a time axis in UTC with tabular numerals and IST as a secondary label.
- **Scale:** at up to 21,601 seconds (6 h) the strip is drawn on a canvas. Where one pixel covers several seconds, it shows the **closest** of them (the worst tier), and the tooltip says "N seconds in this pixel; closest X km". Zooming to a selection re-renders at one second per pixel or wider.
- **Interaction:** clicking or keyboard-focusing a cell opens the per-liftoff detail (`GET /plan/v2/sweeps/{id}/at`). It shows the V1-shaped result, the 18 SDS warning repeated above it, and the objects.
- **Headline** (same text as the summary): the counts per tier and per verdict, with the share of seconds in each. Above the strip: the 18 SDS warning, the "Planning pre-check" label and the cannot-be-CLEAR banner.

```
Closest approach inside the screening radius, per liftoff second  (00:00–02:00 UTC · 7,201 s)
▓▓▒▒░░░░▒▓░░░░▒▒░░·░░░▒▒▒░░░░▓░░▒░░░░░░▒▒░░░░░▓▒░░░░░░▒░░░░░▒▒░░░░░░░░░▓░░░░░░▒░░░
 ▓ under 10 km   ▒ 10–25 km   ░ 25 km to radius   · cannot be CLEAR (unresolved)   (no fill) no qualifying encounter
  low confidence: ·   ··        ·            ·      ·
00:00       00:20       00:40       01:00       01:20       01:40       02:00 UTC
```

**Checked against the live synthetic 550 km sweep** (2026-11-26, read-only, nothing stored):

| Tier | Liftoff seconds | Share |
|---|---:|---:|
| A: under 10 km | 427 | 5.9 % |
| B: 10–25 km | 2,195 | 30.5 % |
| C: 25 km to radius | 4,566 | 63.4 % |
| no resolved object inside | 13 | 0.2 % |

- The closest approach per second has a median of 30.2 km (minimum 1.1, 90th percentile 50.4, maximum 74.3 km).
- Tier-A runs are short: 133 runs, the longest 7 s.

So even when 99.8 % of the window is blocked, the tiers separate the seconds; the strip shows that instead of one solid bar.

---

## 7. Test plan

### 7.1 Synthetic ascent generator (`tests/fixtures/synthetic_ascent.py`, labelled)

- **What it is.** A deterministic **kinematic** profile, not physics:
  1. vertical rise for 10 s;
  2. pitch-over;
  3. a smooth polynomial flight-path-angle schedule to a target altitude (for example 550 km) and an inertial speed of about 7.6 km/s, along a fixed azimuth from a chosen site;
  4. a short coast arc after insertion.
- **Output.** Earth-fixed states in V2 format, `source.synthetic = true`, producer `"Ephemeris synthetic ascent generator — not a real vehicle"`.
- **Not reused.** The parked vehicle simulator is not used, so the fixture has no hidden dependency on code that is flagged off.
- **Generated artefacts** carry `SYNTHETIC` in file names, saved record names and the result header. They are never stored on live except in an explicitly approved end-to-end check, and then only as `synthetic`.

### 7.2 Tests by step

| Area | Tests |
|---|---|
| V2 parser (B1) | Valid file; each field missing; wrong frame labels (ECI, TEME, ECEF without realisation); t₀ ≠ 0; non-monotonic; gap > 15 s; duration > limit; inertial file labelled ITRF (refused by the \|v₀\| check); point 0 far from the site; `trajectory_kind` ≠ fixed_azimuth; window inverted or too long; V1 file to the V2 endpoint and vice versa |
| Frames (B2) | Vallado vector; astropy cross-check (dev-only, skipped with a visible reason if astropy is absent); round trip; pad-point speed and sidereal day; ISS SGP4 consistency; no-EOP bound; leap-second refusal |
| Interpolation (B3) | Hermite error on an analytic Keplerian arc ≤ threshold; the self-check refuses a file with a deliberate kink; the 1-s grid includes every supplied point exactly |
| Single-liftoff screen (B3) | At the window start, V2 converted at L gives the same result as a V1 file built from the same TEME states (same verdict, encounters, unresolved, sentence) |
| Sweep (B5) | **Oracle:** at 20 random L in the window, the sweep's per-liftoff result equals the single screen. **Injected objects** (propagator dependency injection, mechanics only): hits at the window start and end, at 74.9 / 75.1 km, two overlapping objects, intervals merged and split correctly. **One real-SGP4 test** with a crafted OMM for a known geometry. **Scope:** owner hits never appear in a shared sweep; the cache key includes scope. **Cancellation** leaves no partial stored result. |
| Wording lint (B5, B7) | API and UI strings contain no "safe", "cleared", "go/no-go", "window open" or probability; the 18 SDS text is present in every result payload and PDF |
| Performance (B4, B5) | Marked slow and run on request. N = 20,000 synthetic records (real OMM shapes, shared scope), 2-h window, within the budget in 3.4. Peak memory measured. |
| Radius (B8) | Gate mechanics; consistency-table code on a fixture DB; versioned model string stored with the result |
| UI (B7) | Build, headless screenshots: input, running, result with blocked intervals, owner badge, synthetic header |

### 7.3 What real data would add

- **A real supplier trajectory (Earth-fixed, fixed azimuth)** would test:
  - real sample rates and staging transients against the Hermite self-check;
  - real altitude profiles against the band prefilter;
  - whether real providers can actually state a validity window.
- **A past launch with published states**, compared with the first catalogued element set of the launched object, would give an **end-to-end check** of the frame, time and liftoff handling. Agreement within a few km at insertion would catch sign or rotation errors that unit tests share with the code. Public sources are rare; the owner may have one.
- **Real EOP (Option B)** would remove the no-EOP bound (about 0.5 km).
- **Historical element sets around a known event** (Iridium/Cosmos) would give the only "known case" check of the radius that uses real objects.

---

## 8. Risks, open decisions, build order

### 8.1 Risks

| Risk | Mitigation |
|---|---|
| An open interval is read as permission to launch | Wording rules, no green, cannot-be-CLEAR banner, 18 SDS warning above every result, "planning pre-check" label |
| Fixed-azimuth assumption is wrong for the supplier's mission | `trajectory_kind` must be stated; the window is limited to the supplier's declared validity; the assumption is printed on input and result |
| Frame mislabelled by the supplier | Site-distance and \|v₀\| checks; strict frame labels |
| No EOP | Computed bound stated in every result (about 0.48 km at 7,000 km); Option B on approval |
| Fast passes missed between samples | 1-s grid (interpolated or required); step stated in the result |
| Compute or memory runaway (24 h windows, owner scope 30k+) | Limits, one sweep at a time, blocked τ processing, cancellation, B4 measurement before limits are fixed |
| Future windows with ageing elements | 7-day lead limit; the 14-day rule is evaluated at window end + duration; re-run advice in the result |
| Space-Track data leaking through sweep results or caches | Scope in every cache and result key; owner results 404 for others; export guard; assistant never reads sweeps |
| Every LEO window shows CANNOT_SCREEN today (24–72 unresolved) | Stated plainly. Blocked intervals from resolved objects are still useful information. The CelesTrak per-launch fetch (Step 16 plan) and the owner-scope Space-Track pull may reduce the count, but that is not promised. |
| Six-digit catalogue numbers (CelesTrak ran out of five-digit numbers on 2026-07-11) | Already OMM-only, but numbers > 339,999 are rejected by the sgp4 Alpha-5 limit (existing rule). Such objects count as "not screened" and are named in the result. |
| Leap second inside the window | Refused with a reason. The leap-second table is a constant with a stated expiry; after the expiry the conversion is refused until the table is updated (no network check at runtime). |

### 8.2 Decisions (taken by the owner on 2026-11-26)

| # | Decision | Owner's decision |
|---|---|---|
| D1 | EOP: none (≤ 0.5 km bound) or one approved IERS `finals2000A.all` download + weekly refresh | **None.** The bound is stated in every result: the computed figure for the trajectory, not a flat 0.5 km (B2 correction). |
| D2 | astropy as a **dev-only, offline** test reference (`requirements-dev.txt`, `auto_download` off) | **Yes**: test-only, offline, `auto_download` off. pip is the only network use. |
| D3 | Hermite interpolation to 1 s, or require suppliers to send 1-s samples | **Interpolate to 1 s**, with the self-check. |
| D4 | Limits: window ≤ 6 h, duration ≤ 3,600 s, lead ≤ 7 d, step 1 s | **As proposed.** Added: the window limit is configurable per deployment; B4 also reports a 2-core, 12 GB machine (workers = 2). |
| D5 | Radius: floor 75 km + empirical age term (radius-v3), or keep today's formula | **Floor 75 km + empirical term**, applied only after the B8 table is reviewed. |
| D6 | Whether an owner-only Space-Track cross-check of the radius table is wanted (its numbers never ship) | **No.** |
| D7 | Persist sweeps (migration 011, immutable like screens) or keep them in memory only | **Persist.** Migration 011 later; SQL shown first. |
| D8 | Make `valid_liftoff_window_utc` and `trajectory_kind` mandatory | **Mandatory.** |
| D9 | Optional requests: SOCRATES cross-check, historical 2009 sets | **Not now.** |

### 8.3 Build order (stop for review after each step)

| Step | Scope | Touches live? |
|---|---|---|
| **B1** | `ProvidedTrajectoryV2` model and validator, `POST /plan/v2/validate`, the synthetic ascent generator, parser tests. No screening. | No |
| **B2** | `backend/plan/frames.py` (ITRF ↔ TEME, EOP per D1), the Vallado vector transcribed with citation, astropy cross-check (per D2), report of the measured differences in metres | No |
| **B3** | Interpolation (per D3) and the **single-liftoff V2 screen**: convert at L and reuse the V1 screening path unchanged; equivalence test with V1 | No |
| **B4** | **Measure** SGP4 cost and memory on a read-only copy of the live catalogue (shared scope), then propose final limits and budget | Read-only |
| **B5** | Sweep engine (Earth-fixed formulation, blocked τ, worker pool, KD-tree), oracle and injection tests, job progress and cancellation (in-memory job tracker) | No |
| **B6** | Migration **011** (V2 trajectories, sweep results, scope columns): SQL shown, scratch-tested, fresh dump, then **wait for approval**; API persistence | After approval |
| **B7** | UI (section 6), wording lint, headless screenshots | No |
| **B8** | Radius analysis: read-only consistency table (shared scope); the radius-v3 proposal with numbers; the model change only after approval | Read-only |
| **B9** | End-to-end on live with the **synthetic** ascent (approved), final report, `PLAN_AND_STATE.md` update. **Done read-only** (2026-11-27): `docs/internal/plan_v2_b9_report.md` | Read-only |

Standing rules apply throughout: no network without approval (IERS, SOCRATES, history), never delete, migration SQL shown before live, dump first, `ENABLE_BACKGROUND_JOBS=false`, secret scan, one commit per step.
