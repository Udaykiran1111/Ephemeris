"""
Provided Trajectory V2: launch-relative, Earth-fixed input (Plan V2, Step B1).

Design: docs/internal/plan_v2_design.md section 1. V1 (`ProvidedTrajectory`, TEME, locked launch
time) is unchanged; V2 is a separate format recognised by its `format` field.

A V2 file describes the vehicle relative to the rotating Earth (ITRF), with time counted
from liftoff, so one file can be screened at any liftoff time inside the window its
supplier declares valid (`valid_liftoff_window_utc`, mandatory, D8). That only holds for a
fixed-azimuth ascent, so `trajectory_kind` must be "fixed_azimuth" (mandatory, D8).

`validate_v2(raw)` checks everything and reports every problem together (capped at 50),
like the OEM validator. It stores nothing and converts nothing: frame conversion is
backend.plan.frames (B2); screening is B3 onward.
"""
from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.plan.geodesy import ecef_to_geodetic, geodetic_to_ecef_km
from backend.plan.oem import MAX_FILE_BYTES, sha256_hex

log = logging.getLogger(__name__)

FORMAT_ID = "ephemeris.provided-trajectory.v2"
FRAME_ALIASES = {"ITRF": "ITRF", "WGS84_ECEF": "ITRF"}
MAX_ERRORS = 50
MAX_STATES = 10_000
MAX_GAP_S = 15.0
MAX_DURATION_S = 3600.0                     # D4
MIN_RADIUS_KM, MAX_RADIUS_KM = 6300.0, 100000.0
MAX_SPEED_KM_S = 12.0                       # Earth-relative
SITE_MAX_OFFSET_KM = 1.0                    # point 0 vs the declared launch site
PAD_MAX_SPEED_KM_S = 0.1                    # |v0|: an Earth-fixed state on the pad is ~0
START_ALT_KM = (-0.5, 5.0)                  # ellipsoidal height of point 0
SITE_ALT_M = (-500.0, 5000.0)

WINDOW_HOURS_ENV = "EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS"
DEFAULT_MAX_WINDOW_HOURS = 6.0              # D4 (owner machine)
PUBLIC_DEFAULT_MAX_WINDOW_HOURS = 4.0       # EPHEMERIS_DEPLOYMENT=public, until measured on the real host (B4 decision)
WINDOW_HOURS_RANGE = (0.5, 24.0)

V1_ENDPOINTS = "/plan/provided-trajectory/screen or /plan/trajectories?format=json"
V2_ENDPOINT = "/plan/v2/validate"
WRONG_ENDPOINT_FOR_V2 = (f"This is a Provided Trajectory V2 file ({FORMAT_ID}); V1 endpoints accept only TEME "
                         f"files. Send it to {V2_ENDPOINT}.")

TOP_LEVEL_KEYS = ("format", "reference_frame", "time_convention", "position_units", "velocity_units",
                  "launch_site", "valid_liftoff_window_utc", "trajectory_kind", "source", "points")


def max_window_hours() -> float:
    """Per-deployment window limit (D4 + owner addition). Out-of-range or unreadable values fall back."""
    default = (PUBLIC_DEFAULT_MAX_WINDOW_HOURS if os.getenv("EPHEMERIS_DEPLOYMENT", "").strip().lower() == "public"
               else DEFAULT_MAX_WINDOW_HOURS)
    raw = os.getenv(WINDOW_HOURS_ENV)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        value = float("nan")
    lo, hi = WINDOW_HOURS_RANGE
    if not (math.isfinite(value) and lo <= value <= hi):
        log.warning("%s=%r is outside %s-%s h; using %s h", WINDOW_HOURS_ENV, raw, lo, hi, default)
        return default
    return value


# ─── Normalised model (types only; the rules live in validate_v2) ────────────────

class LaunchSiteV2(BaseModel):
    lat_deg: float
    lon_deg: float
    alt_m: float
    datum: Literal["WGS84"]


class LiftoffWindowV2(BaseModel):
    start: datetime
    end: datetime


class SourceV2(BaseModel):
    producer: str
    generated_at: datetime
    description: str | None = None
    synthetic: bool


class PointV2(BaseModel):
    t_sec: float
    pos_ecef_km: tuple[float, float, float]
    vel_ecef_kms: tuple[float, float, float]


class ProvidedTrajectoryV2(BaseModel):
    format: Literal["ephemeris.provided-trajectory.v2"]
    reference_frame: Literal["ITRF"]
    time_convention: Literal["seconds_since_liftoff"]
    position_units: Literal["km"]
    velocity_units: Literal["km/s"]
    launch_site: LaunchSiteV2
    valid_liftoff_window_utc: LiftoffWindowV2
    trajectory_kind: Literal["fixed_azimuth"]
    source: SourceV2
    points: list[PointV2] = Field(..., min_length=2)


# ─── Validation ──────────────────────────────────────────────────────────────

@dataclass
class V2Result:
    ok: bool = False
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    sha256: str | None = None
    summary: dict | None = None
    trajectory: ProvidedTrajectoryV2 | None = None
    truncated: bool = False

    def err(self, msg: str) -> None:
        if len(self.errors) < MAX_ERRORS:
            self.errors.append(msg)
        else:
            self.truncated = True

    def as_dict(self) -> dict:
        errors = list(self.errors)
        if self.truncated:
            errors.append(f"More problems were found; only the first {MAX_ERRORS} are listed.")
        return {"ok": self.ok, "format": FORMAT_ID, "errors": errors, "notes": self.notes, "sha256": self.sha256,
                "summary": self.summary,
                "trajectory": self.trajectory.model_dump(mode="json") if self.trajectory else None}


def is_v2_document(doc: Any) -> bool:
    return isinstance(doc, dict) and doc.get("format") == FORMAT_ID


def _num(value: Any) -> float | None:
    """A finite real number (bool is not a number here)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _utc(value: Any, where: str, res: V2Result) -> datetime | None:
    if not isinstance(value, str):
        res.err(f"{where}: must be an ISO 8601 UTC time string, for example 2027-01-10T14:00:00Z.")
        return None
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        res.err(f"{where}: {value!r} is not an ISO 8601 time.")
        return None
    if when.tzinfo is None or when.utcoffset() is None:
        res.err(f"{where}: must include a UTC offset ('Z' or +00:00).")
        return None
    if when.utcoffset().total_seconds() != 0:
        res.err(f"{where}: must be expressed in UTC ('Z' or +00:00), not {value!r}.")
        return None
    return when.astimezone(timezone.utc)


def _vec(value: Any, where: str, res: V2Result) -> tuple[float, float, float] | None:
    if not isinstance(value, list) or len(value) != 3:
        res.err(f"{where}: must be a list of 3 numbers.")
        return None
    nums = [_num(v) for v in value]
    if any(n is None for n in nums):
        res.err(f"{where}: every component must be a finite number.")
        return None
    return nums[0], nums[1], nums[2]


def _exact(doc: dict, key: str, expected: str, res: V2Result, hint: str = "") -> None:
    if key not in doc:
        res.err(f"{key}: missing (required, must be {expected!r}).")
    elif doc[key] != expected:
        res.err(f"{key}: must be {expected!r}, got {doc[key]!r}.{(' ' + hint) if hint else ''}")


def _check_site(doc: dict, res: V2Result) -> dict | None:
    site = doc.get("launch_site")
    if not isinstance(site, dict):
        res.err("launch_site: missing or not an object (lat_deg, lon_deg, alt_m, datum).")
        return None
    out, ok = {}, True
    for key, lo, hi in (("lat_deg", -90.0, 90.0), ("lon_deg", -180.0, 180.0), ("alt_m", *SITE_ALT_M)):
        v = _num(site.get(key))
        if v is None:
            res.err(f"launch_site.{key}: missing or not a finite number.")
            ok = False
        elif not lo <= v <= hi:
            res.err(f"launch_site.{key}: {v:g} is outside {lo:g} to {hi:g}.")
            ok = False
        else:
            out[key] = v
    if site.get("datum") != "WGS84":
        res.err(f"launch_site.datum: must be 'WGS84', got {site.get('datum')!r}.")
        ok = False
    out["datum"] = "WGS84"
    return out if ok else None


def _check_window(doc: dict, res: V2Result) -> dict | None:
    win = doc.get("valid_liftoff_window_utc")
    if not isinstance(win, dict):
        res.err("valid_liftoff_window_utc: missing (required: the supplier's statement of the liftoff times for "
                "which this Earth-fixed path is valid; object with 'start' and 'end').")
        return None
    start = _utc(win.get("start"), "valid_liftoff_window_utc.start", res)
    end = _utc(win.get("end"), "valid_liftoff_window_utc.end", res)
    if start is None or end is None:
        return None
    if end <= start:
        res.err("valid_liftoff_window_utc: end must be after start.")
        return None
    hours = (end - start).total_seconds() / 3600.0
    limit = max_window_hours()
    if hours > limit + 1e-9:
        # Owner decision 2026-11-26: the deployment limit applies to the requested sweep window only.
        res.notes.append(f"The declared window ({hours:g} h) is longer than this deployment's sweep limit "
                         f"({limit:g} h, {WINDOW_HOURS_ENV}); each sweep must stay within {limit:g} h of it.")
    return {"start": start, "end": end, "hours": hours}


def _check_source(doc: dict, res: V2Result) -> dict | None:
    src = doc.get("source")
    if not isinstance(src, dict):
        res.err("source: missing or not an object (producer, generated_at, synthetic; description optional).")
        return None
    ok = True
    producer = src.get("producer")
    if not isinstance(producer, str) or not producer.strip():
        res.err("source.producer: missing or empty.")
        ok = False
    elif len(producer) > 200:
        res.err("source.producer: longer than 200 characters.")
        ok = False
    generated = _utc(src.get("generated_at"), "source.generated_at", res)
    ok = ok and generated is not None
    desc = src.get("description")
    if desc is not None and (not isinstance(desc, str) or len(desc) > 2000):
        res.err("source.description: must be a string of at most 2,000 characters.")
        ok = False
    if not isinstance(src.get("synthetic"), bool):
        res.err("source.synthetic: missing (required true/false; true marks every result 'SYNTHETIC TRAJECTORY').")
        ok = False
    if not ok:
        return None
    return {"producer": producer, "generated_at": generated, "description": desc, "synthetic": src["synthetic"]}


def _check_points(doc: dict, res: V2Result) -> list[dict] | None:
    pts = doc.get("points")
    if not isinstance(pts, list) or len(pts) < 2:
        res.err("points: missing, or fewer than 2 states.")
        return None
    if len(pts) > MAX_STATES:
        res.err(f"points: {len(pts):,} states; the limit is {MAX_STATES:,}.")
        return None
    out: list[dict] = []
    prev_t: float | None = None
    for i, p in enumerate(pts):
        where = f"points[{i}]"
        if not isinstance(p, dict):
            res.err(f"{where}: must be an object with t_sec, pos_ecef_km, vel_ecef_kms.")
            prev_t = None
            continue
        t = _num(p.get("t_sec"))
        r = _vec(p.get("pos_ecef_km"), f"{where}.pos_ecef_km", res)
        v = _vec(p.get("vel_ecef_kms"), f"{where}.vel_ecef_kms", res)
        if t is None:
            res.err(f"{where}.t_sec: missing or not a finite number.")
        else:
            if i == 0 and t != 0.0:
                res.err(f"points[0].t_sec: must be 0 (seconds since liftoff), got {t:g}.")
            if prev_t is not None:
                if t <= prev_t:
                    res.err(f"{where}.t_sec: {t:g} is not after the previous {prev_t:g}; times must strictly increase.")
                elif t - prev_t > MAX_GAP_S:
                    res.err(f"points[{i - 1}] to {where}: gap of {t - prev_t:g} s exceeds {MAX_GAP_S:g} s.")
            if t > MAX_DURATION_S:
                res.err(f"{where}.t_sec: {t:g} s is beyond the {MAX_DURATION_S:,.0f}-s duration limit.")
        if r is not None:
            rad = math.sqrt(sum(c * c for c in r))
            if not MIN_RADIUS_KM <= rad <= MAX_RADIUS_KM:
                res.err(f"{where}.pos_ecef_km: |r| = {rad:,.3f} km is outside {MIN_RADIUS_KM:,.0f}–{MAX_RADIUS_KM:,.0f} km.")
        if v is not None:
            spd = math.sqrt(sum(c * c for c in v))
            if spd > MAX_SPEED_KM_S:
                res.err(f"{where}.vel_ecef_kms: |v| = {spd:.3f} km/s exceeds {MAX_SPEED_KM_S:g} km/s "
                        "(velocities must be Earth-relative).")
        prev_t = t if t is not None else None
        if t is not None and r is not None and v is not None:
            out.append({"t_sec": t, "pos_ecef_km": r, "vel_ecef_kms": v})
    return out if len(out) == len(pts) else None


def validate_v2_document(doc: Any, res: V2Result) -> V2Result:
    if not isinstance(doc, dict):
        res.err("The document must be a JSON object.")
        return res
    if doc.get("format") != FORMAT_ID:
        if doc.get("reference_frame") == "TEME" or doc.get("time_convention") == "seconds_since_reference_epoch":
            res.err(f"format: this looks like a Provided Trajectory V1 (TEME) file; send it to {V1_ENDPOINTS}. "
                    f"V2 files must have \"format\": \"{FORMAT_ID}\".")
            return res
        res.err(f"format: must be {FORMAT_ID!r}, got {doc.get('format')!r}.")
    unknown = sorted(set(doc) - set(TOP_LEVEL_KEYS))
    if unknown:
        res.notes.append(f"Ignored unknown top-level field(s): {', '.join(unknown[:10])}.")

    frame = doc.get("reference_frame")
    if frame not in FRAME_ALIASES:
        res.err(f"reference_frame: must be 'ITRF' (or the alias 'WGS84_ECEF'), got {frame!r}. Inertial frames "
                "(TEME, ECI, GCRF, J2000) and 'ECEF' without a realisation are rejected, not converted.")
    elif frame != "ITRF":
        res.notes.append(f"reference_frame {frame!r} accepted as an alias of 'ITRF' (they agree at the centimetre level).")
    _exact(doc, "time_convention", "seconds_since_liftoff", res)
    _exact(doc, "position_units", "km", res)
    _exact(doc, "velocity_units", "km/s", res)
    _exact(doc, "trajectory_kind", "fixed_azimuth", res,
           "V2.0 accepts only fixed-azimuth ascents: a plane-targeted ascent changes its ground path with liftoff "
           "time, so it cannot be slid across a window.")
    site = _check_site(doc, res)
    window = _check_window(doc, res)
    source = _check_source(doc, res)
    points = _check_points(doc, res)

    summary: dict = {}
    if points:
        ts = [p["t_sec"] for p in points]
        geo = [ecef_to_geodetic(*p["pos_ecef_km"]) for p in points]
        summary.update(states=len(points), duration_s=ts[-1],
                       max_gap_s=max(b - a for a, b in zip(ts, ts[1:])),
                       max_altitude_km=round(max(g[2] for g in geo), 3))
        h0 = geo[0][2]
        v0 = math.sqrt(sum(c * c for c in points[0]["vel_ecef_kms"]))
        summary["start_speed_m_s"] = round(v0 * 1000.0, 3)
        summary["start_altitude_km"] = round(h0, 4)
        if not START_ALT_KM[0] <= h0 <= START_ALT_KM[1]:
            res.err(f"points[0]: ellipsoidal height {h0:,.3f} km is outside {START_ALT_KM[0]:g} to {START_ALT_KM[1]:g} km; "
                    "an ascent starts on the ground.")
        if v0 >= PAD_MAX_SPEED_KM_S:
            res.err(f"points[0].vel_ecef_kms: |v| = {v0 * 1000:,.1f} m/s at liftoff; an Earth-fixed state on the pad "
                    f"is about 0 (limit {PAD_MAX_SPEED_KM_S * 1000:g} m/s). About 400 m/s suggests an inertial "
                    "(ECI/TEME) state labelled as ITRF.")
        if site:
            sx = geodetic_to_ecef_km(site["lat_deg"], site["lon_deg"], site["alt_m"])
            off = math.dist(sx, points[0]["pos_ecef_km"])
            summary["start_offset_from_site_m"] = round(off * 1000.0, 1)
            if off > SITE_MAX_OFFSET_KM:
                res.err(f"points[0]: {off:,.3f} km from the declared launch site (limit {SITE_MAX_OFFSET_KM:g} km). "
                        "Check the site coordinates and that positions are Earth-fixed.")
    if window:
        summary.update(window_start_utc=window["start"].isoformat().replace("+00:00", "Z"),
                       window_end_utc=window["end"].isoformat().replace("+00:00", "Z"),
                       window_hours=round(window["hours"], 4), window_limit_hours=max_window_hours())
    if source:
        summary["synthetic"] = source["synthetic"]
    res.summary = summary or None
    if res.errors:
        return res
    res.trajectory = ProvidedTrajectoryV2(
        format=FORMAT_ID, reference_frame="ITRF", time_convention="seconds_since_liftoff",
        position_units="km", velocity_units="km/s", launch_site=site,
        valid_liftoff_window_utc={"start": window["start"], "end": window["end"]},
        trajectory_kind="fixed_azimuth", source=source, points=points,
    )
    res.ok = True
    return res


def validate_v2(raw: bytes) -> V2Result:
    """Validate raw V2 JSON bytes. Stores nothing."""
    res = V2Result(sha256=sha256_hex(raw))
    if len(raw) > MAX_FILE_BYTES:
        res.err(f"Document is {len(raw):,} bytes; the limit is {MAX_FILE_BYTES:,} bytes.")
        return res
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        res.err(f"Not valid JSON: {exc}")
        return res
    return validate_v2_document(doc, res)
