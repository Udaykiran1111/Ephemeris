"""
CCSDS OEM (Orbit Ephemeris Message, KVN text form) parser/validator — Step 7.

Accepted (V1, no frame conversion):
  * CENTER_NAME = EARTH, REF_FRAME = TEME, TIME_SYSTEM = UTC
  * exactly one segment (one META_START ... META_STOP block + its data lines)
  * state lines "EPOCH X Y Z X_DOT Y_DOT Z_DOT [X_DDOT Y_DDOT Z_DDOT]" in km and km/s
Rejected with a reason: any other frame (EME2000, ICRF, GCRF, ITRF, …), any other
time system, multiple segments, missing/duplicate metadata keys, malformed lines,
non-finite numbers, duplicate or non-monotonic epochs, gaps > 15 s, out-of-range
position/speed (same V1 rules as the JSON input: backend.plan.models.ProvidedTrajectory),
files over MAX_FILE_BYTES and more than MAX_STATES states.
Ignored with a note: COMMENT lines, covariance blocks, accelerations, unknown
header keywords. One COMMENT is recognised: a COMMENT whose first word is SYNTHETIC (for example
"COMMENT SYNTHETIC — not a real vehicle") marks the trajectory synthetic, exactly like
"synthetic": true in V1 JSON.

The output is a ProvidedTrajectory V1 (reference epoch = first state; t_sec relative
to it), so the screen treats OEM and JSON input identically.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from backend.plan.models import ProvidedTrajectory

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_STATES = 10_000
MAX_ERRORS = 50
# Same V1 limits as backend.plan.models.ProvidedTrajectory (checked per line here so every problem is
# reported together with metadata errors; the model check still runs on the converted trajectory).
MAX_GAP_S = 15.0
MIN_RADIUS_KM, MAX_RADIUS_KM = 6300.0, 100000.0
MAX_SPEED_KM_S = 20.0
ACCEPTED_VERSIONS = ("1.0", "2.0", "3.0")
REQUIRED_META = ("OBJECT_NAME", "OBJECT_ID", "CENTER_NAME", "REF_FRAME", "TIME_SYSTEM", "START_TIME", "STOP_TIME")
KNOWN_META = REQUIRED_META + ("REF_FRAME_EPOCH", "USEABLE_START_TIME", "USEABLE_STOP_TIME",
                              "INTERPOLATION", "INTERPOLATION_DEGREE")

_KV = re.compile(r"^\s*([A-Z_0-9]+)\s*=\s*(.*?)\s*$")
SYNTHETIC_WORD = "SYNTHETIC"


def is_synthetic_comment(stripped_line: str) -> bool:
    """'COMMENT SYNTHETIC ...': the first word after COMMENT is SYNTHETIC (upper case, as written)."""
    words = stripped_line[len("COMMENT"):].replace("—", " ").replace(":", " ").split()
    return stripped_line.startswith("COMMENT") and bool(words) and words[0] == SYNTHETIC_WORD


@dataclass
class OemResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    sha256: str | None = None
    metadata: dict = field(default_factory=dict)
    summary: dict | None = None
    trajectory: ProvidedTrajectory | None = None

    def as_dict(self) -> dict:
        return {
            "ok": self.ok, "errors": self.errors, "notes": self.notes, "sha256": self.sha256,
            "metadata": self.metadata, "summary": self.summary,
            "trajectory": self.trajectory.model_dump(mode="json") if self.trajectory else None,
        }


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def parse_oem_time(text: str) -> datetime:
    """CCSDS ASCII time: YYYY-MM-DDThh:mm:ss[.d…] or YYYY-DDDThh:mm:ss[.d…], UTC (no zone suffix
    expected; a trailing 'Z' is tolerated)."""
    t = text.strip().rstrip("Z")
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d+)?", t)
    if m:
        y, mo, d, hh, mm, ss, frac = m.groups()
        base = datetime(int(y), int(mo), int(d), int(hh), int(mm), int(ss), tzinfo=timezone.utc)
    else:
        m = re.fullmatch(r"(\d{4})-(\d{3})T(\d{2}):(\d{2}):(\d{2})(\.\d+)?", t)
        if not m:
            raise ValueError(f"not a CCSDS UTC time: {text.strip()!r}")
        y, doy, hh, mm, ss, frac = m.groups()
        if not 1 <= int(doy) <= 366:
            raise ValueError(f"day of year out of range: {text.strip()!r}")
        base = datetime(int(y), 1, 1, int(hh), int(mm), int(ss), tzinfo=timezone.utc) + timedelta(days=int(doy) - 1)
    return base + timedelta(seconds=float(frac)) if frac else base


def _fmt_pydantic(exc: ValidationError) -> list[str]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", ()))
        msg = str(e.get("msg", "")).replace("Value error, ", "")
        out.append(f"{loc}: {msg}" if loc else msg)
    return out


def parse_oem(raw: bytes) -> OemResult:
    res = OemResult(ok=False, sha256=sha256_hex(raw))
    err = res.errors.append

    if len(raw) > MAX_FILE_BYTES:
        err(f"File is {len(raw):,} bytes; the limit is {MAX_FILE_BYTES:,} bytes.")
        return res
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        err("File is not UTF-8/ASCII text (KVN OEM expected).")
        return res
    lines = text.splitlines()            # handles \n, \r\n and \r

    comments = covariance_lines = accel_lines = 0
    synthetic_line: int | None = None
    unknown_header: list[str] = []
    header: dict[str, str] = {}
    segments: list[dict] = []            # {"meta": {...}, "meta_line": n, "states": [(line_no, tokens)]}
    in_meta = in_cov = False
    current: dict | None = None
    version_line = None

    for n, line in enumerate(lines, start=1):
        s = line.strip()
        if not s:
            continue
        if s.startswith("COMMENT"):
            comments += 1
            if synthetic_line is None and is_synthetic_comment(s):
                synthetic_line = n
            continue
        if s == "COVARIANCE_START":
            in_cov = True
            continue
        if s == "COVARIANCE_STOP":
            in_cov = False
            continue
        if in_cov:
            covariance_lines += 1
            continue
        if s == "META_START":
            if in_meta:
                err(f"line {n}: META_START inside an open metadata block.")
            in_meta = True
            current = {"meta": {}, "meta_line": n, "states": []}
            segments.append(current)
            continue
        if s == "META_STOP":
            if not in_meta:
                err(f"line {n}: META_STOP without META_START.")
            in_meta = False
            continue
        kv = _KV.match(s)
        if in_meta:
            if not kv:
                err(f"line {n}: expected KEY = value inside the metadata block.")
                continue
            key, val = kv.groups()
            if key in current["meta"]:
                err(f"line {n}: duplicate metadata key {key}.")
            current["meta"][key] = val
            continue
        if kv and not segments:
            key, val = kv.groups()
            if key == "CCSDS_OEM_VERS":
                version_line = n
            elif key not in ("CREATION_DATE", "ORIGINATOR", "MESSAGE_ID"):
                unknown_header.append(key)
            header[key] = val
            continue
        if kv:
            err(f"line {n}: unexpected keyword {kv.group(1)} after the metadata block.")
            continue
        if current is None:
            err(f"line {n}: data line before any META_START block.")
            continue
        current["states"].append((n, s.split()))

    # Header
    vers = header.get("CCSDS_OEM_VERS")
    if vers is None:
        err("Missing CCSDS_OEM_VERS header (must be the first keyword).")
    elif vers not in ACCEPTED_VERSIONS:
        err(f"CCSDS_OEM_VERS = {vers} is not supported (accepted: {', '.join(ACCEPTED_VERSIONS)}).")
    if in_meta:
        err("Metadata block is not closed (missing META_STOP).")
    if in_cov:
        err("Covariance block is not closed (missing COVARIANCE_STOP).")

    # Segments
    if not segments:
        err("No META_START ... META_STOP block found.")
        return res
    if len(segments) > 1:
        err(f"{len(segments)} segments found (META_START at lines "
            f"{', '.join(str(s['meta_line']) for s in segments)}); V1 accepts exactly one segment.")
        return res
    seg = segments[0]
    meta = seg["meta"]
    res.metadata = {k: meta.get(k) for k in KNOWN_META if k in meta}

    for key in REQUIRED_META:
        if key not in meta:
            err(f"Metadata is missing {key}.")
    center = meta.get("CENTER_NAME", "").upper()
    frame = meta.get("REF_FRAME", "").upper()
    tsys = meta.get("TIME_SYSTEM", "").upper()
    if "CENTER_NAME" in meta and center != "EARTH":
        err(f"CENTER_NAME = {meta['CENTER_NAME']}; V1 accepts only EARTH.")
    if "REF_FRAME" in meta and frame != "TEME":
        err(f"REF_FRAME = {meta['REF_FRAME']}; V1 accepts only TEME (the SGP4 catalogue frame). "
            "No frame conversion is applied, so EME2000, ICRF, GCRF, ITRF and others are rejected.")
    if "TIME_SYSTEM" in meta and tsys != "UTC":
        err(f"TIME_SYSTEM = {meta['TIME_SYSTEM']}; V1 accepts only UTC.")
    if "REF_FRAME_EPOCH" in meta:
        res.notes.append("REF_FRAME_EPOCH is ignored for TEME (true-of-date frame); states are used as given.")
    for key in meta:
        if key not in KNOWN_META:
            res.notes.append(f"Metadata key {key} is not used by V1 and was ignored.")

    start = stop = None
    for key in ("START_TIME", "STOP_TIME"):
        if key in meta:
            try:
                value = parse_oem_time(meta[key])
                if key == "START_TIME":
                    start = value
                else:
                    stop = value
            except ValueError as exc:
                err(f"{key}: {exc}.")
    if start and stop and stop < start:
        err("STOP_TIME is before START_TIME.")

    # States
    states = seg["states"]
    if len(states) > MAX_STATES:
        err(f"{len(states):,} states; the limit is {MAX_STATES:,}.")
        return res
    if len(states) < 2:
        err(f"{len(states)} state line(s); at least 2 are required.")
    parsed: list[tuple[int, datetime, list[float]]] = []
    for n, tokens in states:
        if len(res.errors) >= MAX_ERRORS:
            break
        if len(tokens) not in (7, 10):
            err(f"line {n}: expected 7 values (epoch, X, Y, Z, X_DOT, Y_DOT, Z_DOT) or 10 with accelerations; got {len(tokens)}.")
            continue
        if len(tokens) == 10:
            accel_lines += 1
        try:
            t = parse_oem_time(tokens[0])
        except ValueError as exc:
            err(f"line {n}: {exc}.")
            continue
        try:
            nums = [float(x) for x in tokens[1:7]]
        except ValueError:
            err(f"line {n}: position/velocity values must be numbers.")
            continue
        if not all(math.isfinite(x) for x in nums):
            err(f"line {n}: position/velocity values must be finite (no NaN/Infinity).")
            continue
        parsed.append((n, t, nums))

    seen: dict[datetime, int] = {}
    for i, (n, t, nums) in enumerate(parsed):
        if t in seen:
            err(f"line {n}: duplicate epoch {t.isoformat()} (also on line {seen[t]}).")
        seen.setdefault(t, n)
        if i and t < parsed[i - 1][1]:
            err(f"line {n}: epoch {t.isoformat()} is earlier than the previous state (times must increase).")
        if i and (t - parsed[i - 1][1]).total_seconds() > MAX_GAP_S:
            err(f"line {n}: {(t - parsed[i - 1][1]).total_seconds():g} s after the previous state; V1 needs ≤ {MAX_GAP_S:g} s "
                "(no interpolation between states).")
        radius = math.sqrt(sum(x * x for x in nums[:3]))
        speed = math.sqrt(sum(x * x for x in nums[3:]))
        if not MIN_RADIUS_KM <= radius <= MAX_RADIUS_KM:
            err(f"line {n}: position magnitude {radius:,.1f} km is outside {MIN_RADIUS_KM:,.0f}–{MAX_RADIUS_KM:,.0f} km.")
        if speed > MAX_SPEED_KM_S:
            err(f"line {n}: speed {speed:.2f} km/s exceeds {MAX_SPEED_KM_S:g} km/s.")
        if start and t < start - timedelta(milliseconds=1):
            err(f"line {n}: epoch is before START_TIME.")
        if stop and t > stop + timedelta(milliseconds=1):
            err(f"line {n}: epoch is after STOP_TIME.")
        if len(res.errors) >= MAX_ERRORS:
            break

    if synthetic_line is not None:
        res.notes.append(f"Marked SYNTHETIC by the COMMENT on line {synthetic_line}: results will carry "
                         "'SYNTHETIC TRAJECTORY — not a real vehicle'.")
        comments -= 1
    if comments:
        res.notes.append(f"{comments} COMMENT line(s) ignored.")
    if covariance_lines:
        res.notes.append(f"Covariance block ignored ({covariance_lines} line(s)); V1 screening uses no covariance.")
    if accel_lines:
        res.notes.append(f"Accelerations on {accel_lines} state line(s) ignored.")
    if unknown_header:
        res.notes.append(f"Header keyword(s) not used by V1: {', '.join(sorted(set(unknown_header)))}.")

    if res.errors or len(parsed) < 2:
        if len(res.errors) >= MAX_ERRORS:
            res.errors.append(f"Stopped after {MAX_ERRORS} problems.")
        return res

    # Convert to Provided Trajectory V1 and apply the same contract as the JSON input.
    t0 = parsed[0][1]
    payload = {
        "reference_frame": "TEME",
        "reference_epoch_utc": t0.isoformat().replace("+00:00", "Z"),
        "time_convention": "seconds_since_reference_epoch",
        "position_units": "km",
        "velocity_units": "km/s",
        "synthetic": synthetic_line is not None,
        "points": [{"t_sec": round((t - t0).total_seconds(), 6), "pos_eci_km": nums[:3], "vel_eci_kms": nums[3:]}
                   for _, t, nums in parsed],
    }
    try:
        traj = ProvidedTrajectory.model_validate(payload)
    except ValidationError as exc:
        res.errors.extend(_fmt_pydantic(exc))
        return res

    from backend.plan.screen_limits import point_limit_error
    too_many = point_limit_error(len(traj.points))
    if too_many:
        res.errors.append(too_many)
        return res

    ts = [p.t_sec for p in traj.points]
    res.trajectory = traj
    res.summary = {
        "states": len(ts), "duration_s": ts[-1], "max_gap_s": max(b - a for a, b in zip(ts, ts[1:])),
        "reference_epoch_utc": payload["reference_epoch_utc"],
        "object_name": meta.get("OBJECT_NAME"), "object_id": meta.get("OBJECT_ID"),
        "synthetic": traj.synthetic,
        "max_altitude_km": round(max(math.sqrt(sum(c * c for c in p.pos_eci_km)) for p in traj.points) - 6378.137, 1),
    }
    res.ok = True
    return res
