# Ephemeris Machine — Provided Trajectory V1

## Scope

Provided Trajectory is the default Machine workflow. The Reference Vehicle and
Custom Vehicle implementations remain in the codebase; their selection UI is
parked unless `VITE_ENABLE_LEGACY_TRAJECTORY_TIERS=true` is set at frontend
build time.

The API remains the existing Machine API:

- `POST /plan/machines` creates a saved Machine configuration.
- `POST /plan/machines/{machine_id}/run` starts screening.
- `GET /plan/machines/{machine_id}/run-status/{job_id}` exposes progress and
  the final `MasterBatchPlanResponse`.

## JSON input contract

`MissionRequest.provided_trajectory` must be this object. The legacy point
field names are retained for API compatibility; the enclosing
`reference_frame`, rather than those names, establishes their meaning. The
block is a shape template, not orbital data: replace the placeholder with at
least two real customer-supplied state vectors.

```json
{
  "reference_frame": "TEME",
  "reference_epoch_utc": "<UTC ISO-8601 epoch, for example ...Z>",
  "time_convention": "seconds_since_reference_epoch",
  "position_units": "km",
  "velocity_units": "km/s",
  "points": "<customer-supplied TEME state vectors: t_sec, pos_eci_km[3], vel_eci_kms[3]>"
}
```

V1 accepts **only `TEME`**. The catalogue propagator uses native SGP4 TEME
state vectors. Generic `ECI`, GCRF/J2000, ITRF/ECEF, and unspecified frames
are rejected instead of being silently transformed.

Validation rejects missing values, malformed/non-finite vectors, non-UTC or
timezone-naive epochs, a first `t_sec` other than zero, duplicate or
non-monotonic samples, position magnitudes outside 6,300–100,000 km, speeds
above 20 km/s, and source sample gaps over 15 seconds. The 15-second limit is
deliberately conservative because V1 has no continuous-path interpolator.

## Candidate-time and encounter method

For Provided Trajectory, the batch engine enumerates every whole hour in the
requested window, including the window end when it is not itself a whole-hour
sample. A candidate is only screenable when its liftoff time exactly matches
the customer trajectory's `reference_epoch_utc`. Other candidates return
`CANNOT_SCREEN`: changing an absolute TEME ephemeris' timestamps does not
create a physically valid alternative launch path. One-minute rescans remain
available only after a launch-time-parameterized trajectory model is supplied.

For each supplied state sample, the engine propagates available catalogue TLEs
with SGP4 at that sample's candidate timestamp. It computes vector separation
and relative-velocity magnitude, preserves the NORAD ID, and returns one
encounter per NORAD object: that object's smallest **sampled** miss distance.
The results do not claim a continuous-time closest approach between supplied
states.

The customer state vectors are not altered. The original reference epoch stays
in response provenance. A launch-window sweep needs a customer-provided,
launch-time-parameterized trajectory model (or a separately generated TEME
ephemeris for each candidate); V1 does not implement an unvalidated retargeting
transformation.

## Outcomes and ranking

- `CLEAR`: catalogue data was screenable and no object fell within the active
  screening radius at supplied samples.
- `CLOSE_APPROACH`: one or more objects fell within that radius. A high-risk
  encounter retains the legacy rejected plan status; lower-risk encounters can
  remain rankable but are never presented as clear.
- `CANNOT_SCREEN`: missing/stale/incompletely propagated catalogue data, or a
  candidate whose liftoff differs from the absolute supplied ephemeris epoch.
  It is rejected, given no fabricated miss distance, and is never ranked as
  clear.

For a `CLEAR` result, every altitude-relevant catalogue TLE must propagate at
every supplied trajectory sample and must be no more than 14 days old at the
end of the screening window. This matches the existing engine's `>14 day`
stale-TLE quality boundary. TLEs whose epochs are later than a historical
screening window are also rejected. Otherwise the outcome is `CANNOT_SCREEN`.

Ranking is driven by the existing conjunction-risk score and data availability.
Provided trajectories do not receive a simulated vehicle delta-V margin or a
simulated mission-orbit acceptance verdict; those fields are returned as
`null` / “Not assessed.”

## Verification boundary

Offline tests exercise contract parsing, source metadata retention, candidate
generation, `CANNOT_SCREEN`, report rendering, and per-object sampled-closest
deduplication. They do not prove numerical screening accuracy against a live
catalogue, the adequacy of supplied trajectory samples between timestamps, or
physical validity of time-shifting a customer inertial state sequence.
