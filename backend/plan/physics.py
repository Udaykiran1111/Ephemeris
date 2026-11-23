"""
Ephemeris Plan Pillar - 3-DOF Gravity Turn Multi-Stage Ascent Physics Integrator

Implements a 3-DOF point-mass gravity turn ascent model using 4th-order Runge-Kutta (RK4)
integration in Earth-Centered Inertial (ECI) coordinates with multi-stage support, acceleration throttling,
and stage-separated vacuum guidance.

Reference-accuracy model: vehicle parameters are empirically tuned from public user's
guides and are NOT intended for operational launch guidance.
"""
import math
import numpy as np

MU = 398600.4418         # km^3 / s^2
R_EARTH = 6378.137        # km
J2 = 1.08263e-3
OMEGA_EARTH = 7.292115e-5 # rad/s (Earth rotation rate)
RHO_0 = 1.225e9           # kg / km^3 (1.225 kg / m^3)
SCALE_HEIGHT = 8.5        # km
G0_KMS2 = 0.00980665      # km/s^2 (9.80665 m/s^2)

def lat_lon_to_eci(lat_deg: float, lon_deg: float, alt_km: float, gmst_rad: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Converts launch site lat, lon, alt to ECI position and initial velocity due to Earth rotation."""
    phi = math.radians(lat_deg)
    lambda_lon = math.radians(lon_deg) + gmst_rad
    r = R_EARTH + alt_km

    x = r * math.cos(phi) * math.cos(lambda_lon)
    y = r * math.cos(phi) * math.sin(lambda_lon)
    z = r * math.sin(phi)

    pos = np.array([x, y, z], dtype=float)
    v_rot = np.array([-OMEGA_EARTH * y, OMEGA_EARTH * x, 0.0], dtype=float)
    return pos, v_rot

def compute_local_frame(pos: np.ndarray, az_rad: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    up = pos / np.linalg.norm(pos)
    k_hat = np.array([0.0, 0.0, 1.0])
    east = np.cross(k_hat, up)
    if np.linalg.norm(east) < 1e-6:
        east = np.array([1.0, 0.0, 0.0])
    else:
        east /= np.linalg.norm(east)
    north = np.cross(up, east)

    horiz_dir = math.cos(az_rad) * north + math.sin(az_rad) * east
    horiz_dir /= np.linalg.norm(horiz_dir)
    return east, north, up, horiz_dir

def compute_launch_azimuth(lat_deg: float, inc_deg: float) -> float:
    """
    Launch azimuth (radians, clockwise from North) to achieve a target orbital
    inclination from a given launch latitude.

    Uses the standard spherical-trigonometry relation cos(i) = cos(phi)*sin(Az)
    (see e.g. Vallado, "Fundamentals of Astrodynamics and Applications", or
    Wertz, "Space Mission Analysis and Design") - verified against the textbook
    ground-truth case of a due-east launch (Az=90 deg) producing the minimum
    achievable inclination, which equals the launch latitude exactly.

    For posigrade targets (inc <= 90 deg) this returns an azimuth in [0, 90] deg
    (the direct, ascending-node launch - the shorter/less costly of the two
    mirror-image solutions; the other being 180-Az, omitted since we have no
    range-safety constraint data to choose between them). For retrograde
    targets (inc > 90 deg, e.g. sun-synchronous orbits) this correctly returns
    a westward-leaning azimuth in (270, 360) deg rather than clamping into the
    eastward hemisphere, which an earlier acos()-based version of this formula
    could not represent at all (acos's range is limited to [0, 180], which
    cannot express a retrograde/westward launch heading).
    """
    phi = math.radians(lat_deg)
    inc = math.radians(inc_deg)

    min_inc = abs(phi)
    max_inc = math.pi - min_inc
    if inc < min_inc:
        inc = min_inc
    elif inc > max_inc:
        inc = max_inc

    sin_az = math.cos(inc) / max(math.cos(phi), 1e-6)
    sin_az = max(-1.0, min(1.0, sin_az))
    az = math.asin(sin_az)  # principal value in [-pi/2, pi/2]

    if az < 0:
        az += 2.0 * math.pi  # wrap retrograde (negative) solutions into [270, 360) deg

    return az

def gravity_acceleration(pos: np.ndarray) -> np.ndarray:
    x, y, z = pos
    r = np.linalg.norm(pos)
    if r < 1.0:
        return np.zeros(3)

    r_sq = r * r
    r_5 = r_sq * r_sq * r
    z_sq = z * z

    a_grav = -MU / (r * r_sq) * pos

    factor = 1.5 * J2 * MU * (R_EARTH * R_EARTH) / r_5
    j2_x = factor * x * (5.0 * z_sq / r_sq - 1.0)
    j2_y = factor * y * (5.0 * z_sq / r_sq - 1.0)
    j2_z = factor * z * (5.0 * z_sq / r_sq - 3.0)

    return a_grav + np.array([j2_x, j2_y, j2_z])

def atmospheric_density(alt_km: float) -> float:
    if alt_km < 0.0:
        alt_km = 0.0
    if alt_km > 100.0:
        return 0.0
    return RHO_0 * math.exp(-alt_km / SCALE_HEIGHT)

class StageConfig:
    def __init__(self, thrust_n: float, m_wet_kg: float, m_dry_kg: float, burn_time_s: float, max_g: float = 4.0):
        self.thrust_n = thrust_n
        self.m_wet_kg = m_wet_kg
        self.m_dry_kg = m_dry_kg
        self.burn_time_s = burn_time_s
        self.max_g = max_g
        self.mdot = (m_wet_kg - m_dry_kg) / max(burn_time_s, 1.0)

class MultiStageAscentSimulator:
    """
    Two guidance modes, matching the three-tier trajectory-source model:

    - TUNED (tuning_params given): the original per-vehicle hand-tuned pitch
      schedule (gravity-turn pitch angle/exponent, then a raise-apogee /
      coast-to-apoapsis / circularize-at-apoapsis upper-stage sequence). This
      is legitimate for a vehicle we've actually validated - hand-tuning
      isn't the mistake; PRETENDING a hand-tuned schedule was universal was.
      Used for Tier 1 (Validated Reference Vehicle) entries in
      REFERENCE_VEHICLES that carry a `tuning` dict.

    - UNIVERSAL (tuning_params=None, the default): a physics-adaptive
      gravity turn with no per-vehicle constants - a brief vertical kick,
      then pure prograde-tracking of thrust-gained velocity once it's built
      up enough magnitude to be numerically reliable. This is honest,
      approximate, general-purpose guidance for Tier 3 (Custom Vehicle) and
      any reference vehicle not yet individually validated. It reliably
      avoids crashing across widely different vehicle scales but does not
      reliably close a circular orbit (see conversation record) - trajectories
      built this way are labeled confidence="approximate", and conjunction
      screening widens its margin accordingly (see conjunction.py).
    """

    GRAVITY_TURN_KICK_TIME_S = 10.0    # universal - clears the pad vertically
    GRAVITY_TURN_KICK_ANGLE_DEG = 1.5  # universal - small nudge off vertical to break symmetry
    GRAVITY_TURN_TRACKING_SPEED_KMS = 0.35  # universal - minimum thrust-gained speed before prograde-tracking is numerically reliable (see state_derivatives)

    def __init__(
        self,
        lat_deg: float,
        lon_deg: float,
        target_inc_deg: float,
        stages: list[StageConfig],
        cd_area_m2: float = 10.5,
        target_alt_km: float = 600.0,
        payload_mass_kg: float = 0.0,
        tuning_params: dict | None = None,
    ):
        self.lat_deg = lat_deg
        self.lon_deg = lon_deg
        self.target_inc_deg = target_inc_deg
        self.cd_area_m2 = cd_area_m2
        self.target_alt_km = target_alt_km
        self.payload_mass_kg = payload_mass_kg
        self.tuning_params = tuning_params  # None -> universal guidance; dict -> tuned guidance (Tier 1 only)

        # Apply payload mass to the final (upper) stage dry and wet mass only.
        # Payload rides passively on every stage beneath it - it must be
        # counted exactly ONCE (on the stage it never separates from), and
        # must never be added to a lower stage's m_wet_kg without a matching
        # increase to that same stage's m_dry_kg, since StageConfig derives
        # mdot = (m_wet_kg - m_dry_kg) / burn_time_s: adding payload to only
        # one side of that subtraction silently inflates the stage's
        # propellant mass-flow rate by payload_mass_kg / burn_time_s, which
        # both wastes "propellant" that was never real and double-counts
        # payload into the vehicle's total liftoff mass (each stage's
        # m_wet_kg is summed to seed the initial state). Leaving lower
        # stages untouched avoids both problems; the final stage's existing
        # add-to-both-sides handling was already correct (payload cancels
        # out of mdot there, and correctly persists through burnout since
        # it's never jettisoned).
        if payload_mass_kg > 0:
            modified_stages = []
            for idx, s in enumerate(stages):
                if idx == len(stages) - 1:
                    # Final stage carries payload
                    new_stage = StageConfig(
                        thrust_n=s.thrust_n,
                        m_wet_kg=s.m_wet_kg + payload_mass_kg,
                        m_dry_kg=s.m_dry_kg + payload_mass_kg,
                        burn_time_s=s.burn_time_s,
                        max_g=s.max_g,
                    )
                    modified_stages.append(new_stage)
                else:
                    # Lower stages: unchanged. Payload's mass is still felt
                    # here through the vehicle's total inertia (it's summed
                    # into total_wet_mass once, via the final stage above),
                    # but this stage's own propellant burn rate must reflect
                    # only its own propellant.
                    modified_stages.append(s)
            self.stages = modified_stages
        else:
            self.stages = stages

        self.azimuth_rad = compute_launch_azimuth(lat_deg, target_inc_deg)
        self.total_burn_time = sum(s.burn_time_s for s in self.stages)

    def state_derivatives(self, t: float, state: np.ndarray) -> np.ndarray:
        pos = state[0:3]
        vel = state[3:6]
        mass = state[6]

        r = np.linalg.norm(pos)
        v = np.linalg.norm(vel)
        alt_km = max(r - R_EARTH, 0.0)

        v_circ = math.sqrt(MU / max(r, 1.0))

        # 1. Gravity acceleration
        a_g = gravity_acceleration(pos)

        # 2. Atmospheric drag acceleration
        a_d = np.zeros(3)
        if alt_km <= 100.0 and v > 1e-3:
            rho = atmospheric_density(alt_km)
            area_km2 = self.cd_area_m2 * 1e-6
            drag_mag = 0.5 * rho * (v * v) * area_km2 / max(mass, 1.0)
            a_d = -drag_mag * (vel / v)

        # 3. Thrust acceleration & N-Stage Guidance
        # Uses self._active_stage_idx, set by simulate() to the REAL,
        # propellant-tracked current stage - NOT recomputed from elapsed
        # time. This used to call a separate get_current_stage(t) helper
        # that inferred the stage purely from nominal burn_time_s
        # cumulative thresholds, completely independent of simulate()'s own
        # real (propellant-mass-driven) stage-separation tracking. The two
        # would silently disagree whenever an actual burn ran longer than
        # its nominal burn_time_s (e.g. a g-limited throttle-down, see the
        # stage-transition fix in simulate()) - state_derivatives would then
        # apply a LATER stage's thrust/mass-flow to a vehicle that hadn't
        # actually separated yet, which was catastrophically wrong (verified
        # on PSLV: it silently switched to the tiny 15,000N/4kg-s-mdot final
        # stage's parameters while still structurally in stage 1). There is
        # now a single source of truth for "which stage is this."
        stage_idx = self._active_stage_idx
        stage = self.stages[stage_idx]

        # Propellant remaining in current stage
        remaining_wet_after_curr = sum(s.m_wet_kg for s in self.stages[stage_idx + 1:])
        curr_stage_dry = stage.m_dry_kg
        propellant_remaining = mass - (remaining_wet_after_curr + curr_stage_dry)

        if propellant_remaining <= 0.1 and stage_idx == len(self.stages) - 1:
            a_t = np.zeros(3)
            dm_dt = 0.0
        else:
            raw_thrust_kms2 = (stage.thrust_n / 1000.0) / max(mass, 1.0)
            max_thrust_kms2 = stage.max_g * G0_KMS2
            thrust_mag_kms2 = min(raw_thrust_kms2, max_thrust_kms2)

            # Throttle ratio with 60% minimum throttle bound
            min_throttle = 0.60
            throttle_ratio = max(min_throttle, min(1.0, thrust_mag_kms2 / max(raw_thrust_kms2, 1e-6)))
            dm_dt = -stage.mdot * throttle_ratio

            east, north, up, horiz_dir = compute_local_frame(pos, self.azimuth_rad)

            if self.tuning_params is not None:
                # TUNED guidance (Tier 1 - Validated Reference Vehicle only).
                # Hand-tuned per-vehicle pitch schedule + a raise-apogee /
                # coast-to-apoapsis / circularize-at-apoapsis upper-stage
                # sequence. Verified on Falcon 9: 20/20 candidates reached a
                # genuine target_orbit_achieved insertion at a 300km target,
                # and 5/5 tested targets (250-800km) landed within 200km
                # tolerance. This is legitimate for a vehicle we've actually
                # validated - the mistake earlier wasn't hand-tuning itself,
                # it was treating one vehicle's tuned schedule as if it were
                # universal and shipping it as the only guidance mode.
                tp = self.tuning_params
                t_pitch_s = tp.get("t_pitch_s", 12.0)
                pitch_angle_deg = tp.get("pitch_angle_deg", 2.5)
                pitch_exponent = tp.get("pitch_exponent", 0.45)
                upper_initial_elev_deg = tp.get("upper_stage_initial_elev_deg", 35.0)
                upper_elev_exponent = tp.get("upper_stage_elev_exponent", 0.55)

                if stage_idx == 0:
                    t_s1 = stage.burn_time_s
                    if t < t_pitch_s:
                        thrust_dir = up
                    elif t < t_pitch_s + 10.0:
                        pitch_rad = math.radians(pitch_angle_deg) * ((t - t_pitch_s) / 10.0)
                        thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                        thrust_dir /= np.linalg.norm(thrust_dir)
                    else:
                        progress_s1 = (t - t_pitch_s) / max(t_s1 - t_pitch_s, 1.0)
                        pitch_angle = math.radians(pitch_angle_deg + (55.0 - pitch_angle_deg) * (progress_s1 ** pitch_exponent))
                        thrust_dir = math.cos(pitch_angle) * up + math.sin(pitch_angle) * horiz_dir
                        thrust_dir /= np.linalg.norm(thrust_dir)
                else:
                    total_upper_prop = sum(s.m_wet_kg - s.m_dry_kg for s in self.stages[1:])
                    upper_prop_burned = sum(s.m_wet_kg - s.m_dry_kg for s in self.stages[1:stage_idx]) + (stage.m_wet_kg - mass)
                    progress_upper = max(0.0, min(1.0, upper_prop_burned / max(total_upper_prop, 1.0)))

                    v_now = np.linalg.norm(vel)
                    r_now = np.linalg.norm(pos)
                    v_r_now = np.dot(pos, vel) / max(r_now, 1.0)
                    apogee_reached = self._apogee_target_reached
                    coasting = apogee_reached and v_r_now > 0

                    if coasting:
                        thrust_mag_kms2 = 0.0
                        dm_dt = 0.0
                        thrust_dir = vel / max(v_now, 1e-6)
                    else:
                        elev_angle_deg = 0.0 if apogee_reached else upper_initial_elev_deg * (1.0 - (progress_upper ** upper_elev_exponent))
                        pitch_from_up = math.radians(90.0 - elev_angle_deg)
                        thrust_dir = math.cos(pitch_from_up) * up + math.sin(pitch_from_up) * horiz_dir
                        thrust_dir /= np.linalg.norm(thrust_dir)

                        if alt_km >= 160.0 and v > v_circ:
                            throttle = max(0.05, (v_circ / v) ** 2)
                            thrust_mag_kms2 *= throttle
            else:
                # UNIVERSAL guidance (Tier 3 - Custom Vehicle / any
                # not-yet-validated reference vehicle). A brief vertical
                # "kick" clears the pad, then a small fixed-angle lean is HELD
                # (not blended) until enough thrust-gained speed has actually
                # accumulated, then thrust follows the velocity GAINED FROM
                # THRUST (inertial velocity minus the launch site's passive
                # co-rotation velocity at liftoff - see self._v_rot_initial).
                #
                # Two failure modes were found and fixed getting here, both
                # worth keeping in the record since they're exactly the kind
                # of thing that looks fine on one vehicle and silently
                # breaks another: (1) tracking raw inertial velocity instead
                # of thrust-gained velocity - the passive rotational
                # component (~0.3-0.5 km/s, already present at t=0) is
                # comparable to or larger than the thrust-gained vertical
                # velocity in the first several seconds for a high-thrust
                # vehicle, so "prograde" would immediately mean "almost due
                # east" while still just above the pad. (2) switching to
                # prograde-tracking on a FIXED TIMER - the thrust-gained
                # velocity is still tiny in magnitude right after the kick,
                # so its normalized DIRECTION is numerically unstable
                # (dominated by integration noise / J2 / drag
                # perturbations), causing erratic early steering. Switching
                # on a SPEED THRESHOLD instead is self-adapting: a low-thrust
                # vehicle simply takes longer (more seconds) to cross it,
                # with no per-vehicle tuning required.
                #
                # Known, documented limitation: this reliably avoids crashing
                # across widely different vehicle scales (verified across 8
                # vehicle/payload combinations) but does NOT reliably close a
                # circular orbit (perigee > 0) - a v/v_circ-based blend
                # toward horizontal was tried and made results measurably
                # worse (reverted). This is why trajectories built with this
                # mode are labeled confidence="approximate" and get a wider
                # conjunction-screening margin (see conjunction.py).
                vel_gained = vel - self._v_rot_initial
                v_gained_mag = np.linalg.norm(vel_gained)
                if t < self.GRAVITY_TURN_KICK_TIME_S:
                    thrust_dir = up
                elif v_gained_mag < self.GRAVITY_TURN_TRACKING_SPEED_KMS:
                    pitch_rad = math.radians(self.GRAVITY_TURN_KICK_ANGLE_DEG)
                    thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                    thrust_dir /= np.linalg.norm(thrust_dir)
                else:
                    thrust_dir = vel_gained / v_gained_mag

            # Safety net against runaway hyperbolic overshoot once already
            # above a reasonable orbital-class altitude and past local
            # circular velocity - universal (uses the current radius's own
            # v_circ, no target-altitude dependency), so it applies equally
            # regardless of vehicle, guidance mode, or requested destination.
            if alt_km >= 160.0 and v > v_circ:
                throttle = max(0.05, (v_circ / v) ** 2)
                thrust_mag_kms2 *= throttle

            a_t = thrust_mag_kms2 * thrust_dir

        a_total = a_g + a_d + a_t
        return np.array([vel[0], vel[1], vel[2], a_total[0], a_total[1], a_total[2], dm_dt])

    def simulate(self, dt_s: float = 1.0) -> list[tuple[float, np.ndarray, float, float, float, int]]:
        """
        Returns a list of (t_sec, state, alt_km, perigee_km, apogee_km, stage_index)
        tuples. perigee_km/apogee_km are the OSCULATING (instantaneous) orbital
        elements at that instant - i.e. "if the engine cut off right now, this is
        the orbit you'd be in" - which is exactly what a live apoapsis/periapsis
        readout during playback should show (matching how real flight telemetry
        and rocket-simulator UIs display it throughout ascent, not just at
        burnout). self.stage_events and self.last_termination_reason are
        populated as a side effect for building a mission-event timeline
        (LIFTOFF / MECO / stage separations / SECO / orbit insertion).
        """
        pos0, vel0 = lat_lon_to_eci(self.lat_deg, self.lon_deg, 0.0)
        total_wet_mass = sum(s.m_wet_kg for s in self.stages)
        state = np.array([pos0[0], pos0[1], pos0[2], vel0[0], vel0[1], vel0[2], total_wet_mass], dtype=float)

        # The launch site's passive co-rotation velocity (from lat_lon_to_eci)
        # is already ~0.3-0.5 km/s, purely horizontal, and present at t=0
        # before any thrust at all. Gravity-turn guidance must track velocity
        # GAINED FROM THRUST, not raw inertial velocity - otherwise this
        # passive rotational component (unrelated to how the vehicle has
        # actually been steered) dominates the "prograde" direction within
        # the first few seconds for any high-thrust vehicle, causing an
        # immediate, premature near-horizontal pitch-over while still just
        # above the pad. Verified as the actual cause of Falcon 9 failing to
        # leave the ground under the initial version of this guidance.
        self._v_rot_initial = vel0.copy()

        t = 0.0
        trajectory = []
        current_stage_idx = 0
        stages_separated = [False] * len(self.stages)
        final_dry_mass = self.stages[-1].m_dry_kg

        self.stage_events: list[dict] = [{"label": "LIFTOFF", "t_sec": 0.0, "alt_km": 0.0}]
        self.last_termination_reason = "unknown"
        max_alt_reached_km = 0.0
        self._apogee_target_reached = False  # only used by TUNED guidance (see state_derivatives)

        while True:
            # Propellant-driven stage transition. Previously this also had a
            # `t >= next_start` (nominal burn_time_s) fallback OR'd in - that
            # was a genuine bug, not a safety guard: whenever a stage's
            # acceleration exceeds its own max_g limit partway through the
            # burn (very common - fixed thrust + depleting mass means accel
            # rises through a burn, and high-thrust solid boosters like
            # PSLV's stage 0 commonly cross their g-limit before nominal
            # burnout), the resulting throttle-down means the stage does NOT
            # finish burning its propellant by its nominal burn_time_s. The
            # time-based fallback would force separation anyway, jettisoning
            # only the stage's dry mass while leaving thousands of kg of
            # UNBURNED propellant attached as uncounted phantom mass for
            # every subsequent stage - silently sabotaging their mass ratios
            # and, in turn, their delta-v. Verified directly on PSLV: stage 0
            # was throttle-capped from ~t=60s onward, and removing this
            # fallback was the difference between reaching orbit and not.
            # burn_time_s remains meaningful as the mdot-calibration input
            # (via StageConfig.mdot) and typically still matches actual burn
            # duration when a stage never hits its g-limit - it's just no
            # longer allowed to truncate a burn that legitimately needs more
            # time.
            if current_stage_idx < len(self.stages) - 1:
                remaining_wet = sum(s.m_wet_kg for s in self.stages[current_stage_idx + 1:])
                curr_dry = self.stages[current_stage_idx].m_dry_kg
                prop_left = state[6] - (remaining_wet + curr_dry)

                if prop_left <= 1.0 and not stages_separated[current_stage_idx]:
                    state[6] -= curr_dry
                    stages_separated[current_stage_idx] = True
                    event_label = "MECO" if current_stage_idx == 0 else f"STAGE-{current_stage_idx + 1}-SEP"
                    self.stage_events.append({"label": event_label, "t_sec": t, "alt_km": max(np.linalg.norm(state[0:3]) - R_EARTH, 0.0)})
                    current_stage_idx += 1

            pos = state[0:3]
            vel = state[3:6]
            r = np.linalg.norm(pos)
            v = np.linalg.norm(vel)
            v_circ = math.sqrt(MU / max(r, 1.0))
            v_r = np.dot(pos, vel) / max(r, 1.0)
            alt_km = max(r - R_EARTH, 0.0)

            # Vis-viva osculating elements calculation at each timestep
            pos_norm = np.linalg.norm(pos)
            vel_norm = np.linalg.norm(vel)
            h_vec = np.cross(pos, vel)
            h_mag = np.linalg.norm(h_vec)
            energy = 0.5 * (vel_norm * vel_norm) - MU / max(pos_norm, 1.0)

            if energy < 0:
                sma = -MU / (2.0 * energy)
                ecc = math.sqrt(max(0.0, 1.0 + (2.0 * energy * h_mag * h_mag) / (MU * MU)))
                perigee_km = sma * (1.0 - ecc) - R_EARTH
                apogee_km = sma * (1.0 + ecc) - R_EARTH
            else:
                perigee_km = -R_EARTH
                apogee_km = 99999.0
                ecc = 1.0

            trajectory.append((t, state.copy(), alt_km, perigee_km, apogee_km, current_stage_idx))
            max_alt_reached_km = max(max_alt_reached_km, alt_km)

            # Ground-impact termination: only fires once the vehicle has
            # genuinely climbed well clear of the pad (past 5km - comfortably
            # past even a slow, low-TWR liftoff climb-out) and is now
            # descending back through near-zero altitude. Without the
            # "already climbed" and "currently descending" conditions, this
            # falsely triggered on low-thrust-to-weight vehicles (e.g. Atlas V)
            # that are still slowly climbing through the first few meters at
            # t=5-6s - that's a normal liftoff, not a crash.
            if max_alt_reached_km > 5.0 and alt_km <= 0.05 and v_r < 0:
                self.last_termination_reason = "ground_impact"
                self.stage_events.append({"label": "GROUND IMPACT", "t_sec": t, "alt_km": 0.0})
                break

            is_final_stage = (current_stage_idx == len(self.stages) - 1)
            propellant_exhausted = is_final_stage and (state[6] <= final_dry_mass + 0.5)

            # Target-orbit-achieved cutoff: with closed-loop guidance now actively
            # steering toward self.target_alt_km, the burn should stop once a
            # near-circular orbit at the target altitude is actually reached,
            # rather than always continuing to full propellant depletion. This is
            # what makes delta-v margin a real, non-zero, differentiable quantity.
            ORBIT_TOLERANCE_KM = 15.0
            orbit_achieved = (
                is_final_stage
                and energy < 0
                and perigee_km > 0
                and abs(apogee_km - self.target_alt_km) < ORBIT_TOLERANCE_KM
                and abs(perigee_km - self.target_alt_km) < ORBIT_TOLERANCE_KM
            )

            if orbit_achieved:
                self.last_termination_reason = "target_orbit_achieved"
                self.stage_events.append({"label": "SECO / ORBIT INSERTION", "t_sec": t, "alt_km": alt_km})
                break

            if propellant_exhausted:
                self.last_termination_reason = "propellant_exhausted"
                self.stage_events.append({"label": "SECO", "t_sec": t, "alt_km": alt_km})
                break

            self._active_stage_idx = current_stage_idx  # single source of truth for state_derivatives (see its docstring)

            if self.tuning_params is not None and apogee_km >= self.target_alt_km:
                self._apogee_target_reached = True  # one-way ratchet - see TUNED guidance branch in state_derivatives

            k1 = self.state_derivatives(t, state)
            k2 = self.state_derivatives(t + 0.5 * dt_s, state + 0.5 * dt_s * k1)
            k3 = self.state_derivatives(t + 0.5 * dt_s, state + 0.5 * dt_s * k2)
            k4 = self.state_derivatives(t + dt_s, state + dt_s * k3)

            state += (dt_s / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            t += dt_s

            if t > 2000.0:
                self.last_termination_reason = "max_time_exceeded"
                self.stage_events.append({"label": "GUIDANCE TIMEOUT", "t_sec": t, "alt_km": alt_km})
                break

        return trajectory
