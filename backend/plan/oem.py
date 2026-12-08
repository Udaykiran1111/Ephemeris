"""
CCSDS OEM (Orbit Ephemeris Message, KVN text form) parser/validator (Step 7; real-file support S5 phase 3).

Accepted:
  * CENTER_NAME = EARTH; TIME_SYSTEM = UTC; REF_FRAME = TEME, or EME2000 (J2000), which is converted to TEME
    with the validated transform (backend.plan.eme2000, same as tools/accuracy/iss_vs_nasa.py)
  * CCSDS_OEM_VERS 1.0, 2.0 or 3.0; exactly one segment (one META_START ... META_STOP block + its data lines)
  * state lines "EPOCH X Y Z X_DOT Y_DOT Z_DOT [X_DDOT Y_DDOT Z_DDOT]" in km and km/s
  * keywords in any letter case (CCSDS asks for upper case; a note says so), CRLF, a UTF-8 BOM, comments
    anywhere, blank lines
Rejected with a reason: any other frame (ICRF, GCRF, ITRF, ...), any other time system (TAI, TDB, UT1, ...), any
other centre (MOON, ...), multiple segments, XML ("KVN only"), missing/duplicate metadata keys, malformed lines,
non-finite numbers, duplicate or decreasing epochs, implausible magnitudes (radius outside 6,300 - 1,500,000 km or
speed over 20 km/s: for example metres instead of km), files over MAX_FILE_BYTES and more than MAX_STATES states.
Ignored with a note: COMMENT lines, covariance blocks, accelerations, unknown header keywords.
One COMMENT is recognised: a COMMENT whose first word is SYNTHETIC marks the trajectory synthetic, exactly like
"synthetic": true in V1 JSON. A COMMENT naming a NORAD id ("NORAD 25544", "NORAD_CAT_ID = 25544") is kept in the
metadata for self-exclusion.

Screening window (real files span days; a screen covers one slice): start/end inside the usable span
(USEABLE_START_TIME/USEABLE_STOP_TIME when given, else the file's states); default the first 2 hours; at most
MAX_WINDOW_S (from the V1 limit of MAX_SCREEN_POINTS states at <= 10 s). The slice is screened
  * at the file's own states when they are already <= 15 s apart and at most MAX_SCREEN_POINTS, else
  * on a uniform grid of at most 10 s from the window start to its end, each grid state interpolated by cubic
    Hermite from the two file states around it (positions and velocities). Never decimated. The step, the number
    of interpolated states and an interpolation error bound are stated; a bound over MAX_INTERP_ERROR_KM refuses
    the window.
The slice must stay within 100,000 km of Earth (the V1 limit; nothing in the catalogue is further out).

The output is a ProvidedTrajectory V1 of the slice (reference epoch = slice start; t_sec relative to it), so the
screen treats OEM and JSON input identically.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from bisect import bisect_right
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
ACCEPTED_FRAMES = ("TEME", "EME2000")
FILE_MAX_RADIUS_KM = 1_500_000.0       # whole file: Earth's sphere of influence (trans-lunar files fit)
DEFAULT_WINDOW_S = 7200.0              # first 2 hours of the usable span
SCREEN_STEP_S = 10.0                   # interpolation grid, at most this step
MAX_WINDOW_S = 19_990.0                # (MAX_SCREEN_POINTS - 1) x SCREEN_STEP_S: 5 h 33 min 10 s
MAX_INTERP_ERROR_KM = 1.0
HTML_MESSAGE = ("This file is an HTML web page, not an OEM (it was probably saved from a download page instead "
                "of the file itself). Download the OEM text file and upload that.")
MAX_SCREEN_POINTS_TEXT = "2,000"
MU_KM3_S2 = 398600.4418
XML_MESSAGE = ("This is a CCSDS OEM in XML form. Ephemeris reads KVN only (the plain-text form); export the "
               "OEM as KVN and upload that.")
REQUIRED_META = ("OBJECT_NAME", "OBJECT_ID", "CENTER_NAME", "REF_FRAME", "TIME_SYSTEM", "START_TIME", "STOP_TIME")
KNOWN_META = REQUIRED_META + ("REF_FRAME_EPOCH", "USEABLE_START_TIME", "USEABLE_STOP_TIME",
                              "INTERPOLATION", "INTERPOLATION_DEGREE")

_KV = re.compile(r"^\s*([A-Za-z_0-9]+)\s*=\s*(.*?)\s*$")
_DESIGNATOR = re.compile(r"^(\d{4})-?(\d{3})-?([A-Z]{1,3})$")
_NORAD_COMMENT = re.compile(r"\bNORAD(?:[ _-]?CAT(?:ALOG)?)?(?:[ _-]?(?:ID|NUMBER|NO))?\s*[:=#]?\s*(\d{1,9})\b", re.I)
SYNTHETIC_WORD = "SYNTHETIC"


def normalize_designator(text: str | None) -> str | None:
    """'1998-067-A', '1998-067A', '1998067a' -> '1998-067A'; anything else -> None."""
    m = _DESIGNATOR.match((text or "").strip().upper().replace(" ", ""))
    return f"{m.group(1)}-{m.group(2)}{m.group(3)}" if m else None


def _parse_window_time(value, name: str) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        t = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{name} {value!r} is not a time (use 2026-12-08T12:00:00Z).")
    return t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _dur(seconds: float) -> str:
    s = int(round(seconds))
    if s >= 86400:
        return f"{s / 86400:.1f} d"
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    parts = [f"{h} h" if h else "", f"{m} min" if m else "", f"{sec} s" if sec or not (h or m) else ""]
    return " ".join(x for x in parts if x)


def hermite(t0: float, p0, v0, t1: float, p1, v1, t: float) -> tuple[list[float], list[float]]:
    """Cubic Hermite position and velocity at t from the states at t0 and t1 (seconds)."""
    h = t1 - t0
    s = (t - t0) / h
    s2, s3 = s * s, s * s * s
    h00, h10, h01, h11 = 2 * s3 - 3 * s2 + 1, s3 - 2 * s2 + s, -2 * s3 + 3 * s2, s3 - s2
    d00, d10, d01, d11 = 6 * s2 - 6 * s, 3 * s2 - 4 * s + 1, -6 * s2 + 6 * s, 3 * s2 - 2 * s
    pos = [h00 * a + h10 * h * b + h01 * c + h11 * h * d for a, b, c, d in zip(p0, v0, p1, v1)]
    vel = [(d00 * a + d10 * h * b + d01 * c + d11 * h * d) / h for a, b, c, d in zip(p0, v0, p1, v1)]
    return pos, vel


def interpolation_bound_km(gap_s: float, r_min_km: float) -> float:
    """Cubic Hermite error bound h^4/384 * max|r|, with |r| <= 3 mu^2 / r^5 for a two-body orbit (the factor
    3 covers eccentric orbits; tested against Keplerian truth in tests/test_oem_real.py). Thrust is not modelled."""
    return gap_s ** 4 / 384.0 * 3.0 * MU_KM3_S2 ** 2 / r_min_km ** 5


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


def parse_oem(raw: bytes, window_start=None, window_end=None) -> OemResult:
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
    head_l = text.lstrip()[:2000].lower()
    if head_l.startswith(("<!doctype html", "<html")) or "<html" in head_l[:200]:
        err(HTML_MESSAGE)
        return res
    if head_l.startswith(("<?xml", "<oem ", "<oem>")) or "<oem" in head_l:
        err(XML_MESSAGE)
        return res
    lines = text.splitlines()            # handles \n, \r\n and \r
    lowercase_keys = 0
    comment_norad: int | None = None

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
        word = s.split(None, 1)[0]
        if word.upper() in ("COMMENT", "META_START", "META_STOP", "COVARIANCE_START", "COVARIANCE_STOP") \
                and word != word.upper():
            lowercase_keys += 1
            s = word.upper() + s[len(word):]
        if s.startswith("COMMENT"):
            comments += 1
            if synthetic_line is None and is_synthetic_comment(s):
                synthetic_line = n
            m_norad = _NORAD_COMMENT.search(s)
            if m_norad and comment_norad is None:
                comment_norad = int(m_norad.group(1))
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
        if kv and kv.group(1) != kv.group(1).upper():
            lowercase_keys += 1
        if kv:
            kv = _KV.match(kv.group(1).upper() + " = " + kv.group(2))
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
    if comment_norad is not None:
        res.metadata["COMMENT_NORAD_ID"] = comment_norad

    for key in REQUIRED_META:
        if key not in meta:
            err(f"Metadata is missing {key}.")
    center = meta.get("CENTER_NAME", "").upper()
    frame = meta.get("REF_FRAME", "").upper()
    tsys = meta.get("TIME_SYSTEM", "").upper()
    if "CENTER_NAME" in meta and center != "EARTH":
        err(f"CENTER_NAME = {meta['CENTER_NAME']}; Ephemeris accepts only EARTH (Earth-centred states).")
    if "REF_FRAME" in meta and frame not in ACCEPTED_FRAMES:
        err(f"REF_FRAME = {meta['REF_FRAME']}; Ephemeris accepts only TEME (the SGP4 catalogue frame) or EME2000 "
            "(J2000, converted to TEME). ICRF, GCRF, ITRF and other frames are rejected.")
    if "TIME_SYSTEM" in meta and tsys != "UTC":
        err(f"TIME_SYSTEM = {meta['TIME_SYSTEM']}; Ephemeris accepts only UTC (TAI, TDB, UT1, GPS and others are "
            "rejected, not converted).")
    if "REF_FRAME_EPOCH" in meta:
        res.notes.append(f"REF_FRAME_EPOCH is ignored for {frame or 'this frame'}; states are used as given.")
    for key in meta:
        if key not in KNOWN_META:
            res.notes.append(f"Metadata key {key} is not used by Ephemeris and was ignored.")

    times: dict[str, datetime] = {}
    for key in ("START_TIME", "STOP_TIME", "USEABLE_START_TIME", "USEABLE_STOP_TIME"):
        if key in meta:
            try:
                times[key] = parse_oem_time(meta[key])
            except ValueError as exc:
                err(f"{key}: {exc}.")
    start, stop = times.get("START_TIME"), times.get("STOP_TIME")
    if start and stop and stop < start:
        err("STOP_TIME is before START_TIME.")
    u_start, u_stop = times.get("USEABLE_START_TIME"), times.get("USEABLE_STOP_TIME")
    if u_start and u_stop and u_stop <= u_start:
        err("USEABLE_STOP_TIME is not after USEABLE_START_TIME.")
    if start and u_start and u_start < start - timedelta(milliseconds=1):
        err("USEABLE_START_TIME is before START_TIME.")
    if stop and u_stop and u_stop > stop + timedelta(milliseconds=1):
        err("USEABLE_STOP_TIME is after STOP_TIME.")

    # States: whole-file checks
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
    metres_hint = False
    for i, (n, t, nums) in enumerate(parsed):
        if t in seen:
            err(f"line {n}: duplicate epoch {t.isoformat()} (also on line {seen[t]}).")
        seen.setdefault(t, n)
        if i and t < parsed[i - 1][1]:
            err(f"line {n}: epoch {t.isoformat()} is earlier than the previous state (times must increase).")
        radius = math.sqrt(sum(x * x for x in nums[:3]))
        speed = math.sqrt(sum(x * x for x in nums[3:]))
        if not MIN_RADIUS_KM <= radius <= FILE_MAX_RADIUS_KM:
            err(f"line {n}: position magnitude {radius:,.1f} km is outside {MIN_RADIUS_KM:,.0f}–{FILE_MAX_RADIUS_KM:,.0f} km.")
        if speed > MAX_SPEED_KM_S:
            err(f"line {n}: speed {speed:.2f} km/s exceeds {MAX_SPEED_KM_S:g} km/s.")
        if radius > 1e6 and speed > 1000:
            metres_hint = True
        if start and t < start - timedelta(milliseconds=1):
            err(f"line {n}: epoch is before START_TIME.")
        if stop and t > stop + timedelta(milliseconds=1):
            err(f"line {n}: epoch is after STOP_TIME.")
        if len(res.errors) >= MAX_ERRORS:
            break
    if metres_hint:
        res.errors.insert(0, "Positions and speeds are about 1,000 times too large: the values look like metres and "
                             "m/s. OEM states must be in km and km/s.")

    if synthetic_line is not None:
        res.notes.append(f"Marked SYNTHETIC by the COMMENT on line {synthetic_line}: results will carry "
                         "'SYNTHETIC TRAJECTORY — not a real vehicle'.")
        comments -= 1
    if comments:
        res.notes.append(f"{comments} COMMENT line(s) ignored.")
    if covariance_lines:
        res.notes.append(f"Covariance block accepted and ignored ({covariance_lines} line(s)); screening uses no covariance.")
    if accel_lines:
        res.notes.append(f"Acceleration columns accepted and ignored on {accel_lines} state line(s).")
    if unknown_header:
        res.notes.append(f"Header keyword(s) not used by Ephemeris: {', '.join(sorted(set(unknown_header)))}.")
    if lowercase_keys:
        res.notes.append(f"{lowercase_keys} keyword(s) in lower case were read as upper case (CCSDS asks for upper case).")

    if res.errors or len(parsed) < 2:
        if len(res.errors) >= MAX_ERRORS:
            res.errors.append(f"Stopped after {MAX_ERRORS} problems.")
        return res

    # Usable span
    span0 = max(parsed[0][1], u_start) if u_start else parsed[0][1]
    span1 = min(parsed[-1][1], u_stop) if u_stop else parsed[-1][1]
    usable = [x for x in parsed if span0 - timedelta(milliseconds=1) <= x[1] <= span1 + timedelta(milliseconds=1)]
    if len(usable) < 2:
        err("Fewer than 2 states fall inside USEABLE_START_TIME – USEABLE_STOP_TIME.")
        return res
    span0, span1 = usable[0][1], usable[-1][1]
    if len(usable) < len(parsed):
        res.notes.append(f"{len(parsed) - len(usable)} state(s) outside USEABLE_START_TIME – USEABLE_STOP_TIME "
                         "were not used.")

    # Screening window
    try:
        ws = _parse_window_time(window_start, "Window start") if window_start else span0
        we = _parse_window_time(window_end, "Window end") if window_end else min(ws + timedelta(seconds=DEFAULT_WINDOW_S), span1)
    except ValueError as exc:
        err(str(exc))
        return res
    is_default = not window_start and not window_end
    if not (span0 - timedelta(milliseconds=1) <= ws < span1) or not (span0 < we <= span1 + timedelta(milliseconds=1)):
        err(f"The screening window {_iso(ws)} – {_iso(we)} must lie inside the file's usable span "
            f"{_iso(span0)} – {_iso(span1)}.")
        return res
    if we <= ws:
        err("The screening window end must be after its start.")
        return res
    dur = (we - ws).total_seconds()
    if dur > MAX_WINDOW_S + 1e-6:
        err(f"The screening window is {_dur(dur)}; one screen covers at most {_dur(MAX_WINDOW_S)} "
            f"({MAX_SCREEN_POINTS_TEXT} states at ≤ {SCREEN_STEP_S:g} s, the V1 time budget). Screen the file in "
            "several windows.")
        return res

    # Slice: file states as they are, or a stated interpolation grid (never decimation)
    ft = [(x[1] - span0).total_seconds() for x in usable]
    a0, b0 = (ws - span0).total_seconds(), (we - span0).total_seconds()
    inside = [x for x, tt in zip(usable, ft) if a0 - 1e-3 <= tt <= b0 + 1e-3]
    inside_gaps = [(q[1] - p_[1]).total_seconds() for p_, q in zip(inside, inside[1:])]
    from backend.plan.screen_limits import MAX_SCREEN_POINTS
    as_is = (len(inside) >= 2 and abs((inside[0][1] - ws).total_seconds()) < 1e-3
             and abs((inside[-1][1] - we).total_seconds()) < 1e-3
             and max(inside_gaps) <= MAX_GAP_S and len(inside) <= MAX_SCREEN_POINTS)
    if as_is:
        grid = [(x[1] - ws).total_seconds() for x in inside]
        pos = [x[2][:3] for x in inside]
        vel = [x[2][3:] for x in inside]
        interpolated, bound, used_gap = 0, 0.0, max(inside_gaps)
        mode = "file states"
    else:
        n_steps = max(1, math.ceil(dur / SCREEN_STEP_S - 1e-9))
        step = dur / n_steps
        grid, pos, vel = [], [], []
        interpolated, bound, used_gap, worst_at = 0, 0.0, 0.0, None
        for k in range(n_steps + 1):
            tt = a0 + k * step
            j = bisect_right(ft, tt + 1e-6) - 1
            if abs(ft[j] - tt) < 1e-6:
                pv = usable[j][2]
                pos.append(pv[:3]), vel.append(pv[3:])
            else:
                j = min(j, len(ft) - 2)
                (_, _, s0), (_, _, s1) = usable[j], usable[j + 1]
                gap = ft[j + 1] - ft[j]
                r_min = min(math.sqrt(sum(c * c for c in s0[:3])), math.sqrt(sum(c * c for c in s1[:3])))
                b = interpolation_bound_km(gap, r_min)
                if b > bound:
                    bound, worst_at = b, usable[j][1]
                used_gap = max(used_gap, gap)
                pp, vv = hermite(ft[j], s0[:3], s0[3:], ft[j + 1], s1[:3], s1[3:], tt)
                pos.append(pp), vel.append(vv)
                interpolated += 1
            grid.append(round(k * step, 6))
        if bound > MAX_INTERP_ERROR_KM:
            err(f"File states around {_iso(worst_at)} are too far apart to interpolate reliably (error bound "
                f"{bound:.1f} km > {MAX_INTERP_ERROR_KM:g} km). Choose another window or supply denser states.")
            return res
        mode = f"interpolated grid, step {step:g} s"

    # Frame: EME2000 -> TEME (one rotation at the slice midpoint)
    conversion = None
    if frame == "EME2000":
        import numpy as np
        from backend.plan import eme2000
        r_t, v_t = eme2000.convert_states(np.array(pos, float), np.array(vel, float), ws + (we - ws) / 2)
        pos, vel = r_t.tolist(), v_t.tolist()
        conversion = f"EME2000 converted to TEME (one rotation at the slice midpoint; {eme2000.FRAME_NOTE})."
        res.notes.append(conversion)

    far = max(math.sqrt(sum(c * c for c in p_)) for p_ in pos)
    if far > MAX_RADIUS_KM:
        err(f"The screening window reaches {far:,.0f} km from Earth's centre; a screen covers only states within "
            f"{MAX_RADIUS_KM:,.0f} km (nothing in the catalogue is further out). Choose a window closer to Earth.")
        return res

    t0 = ws
    payload = {
        "reference_frame": "TEME",
        "reference_epoch_utc": _iso(t0),
        "time_convention": "seconds_since_reference_epoch",
        "position_units": "km",
        "velocity_units": "km/s",
        "synthetic": synthetic_line is not None,
        "points": [{"t_sec": tt, "pos_eci_km": list(pp), "vel_eci_kms": list(vv)} for tt, pp, vv in zip(grid, pos, vel)],
    }
    try:
        traj = ProvidedTrajectory.model_validate(payload)
    except ValidationError as exc:
        res.errors.extend(_fmt_pydantic(exc))
        return res

    from backend.plan.screen_limits import point_limit_error
    too_many = point_limit_error(len(traj.points))
    if too_many:                                  # cannot happen with the grid rule; kept as a guard
        res.errors.append(too_many)
        return res

    ts = [p.t_sec for p in traj.points]
    origin = ("default: the first 2 hours of the usable span" if is_default and dur >= DEFAULT_WINDOW_S - 1e-6
              else "default: the whole usable span (shorter than 2 hours)" if is_default else "chosen window")
    if as_is:
        how = f"{len(ts):,} file states (at most {used_gap:g} s apart), not interpolated"
    else:
        how = (f"{len(ts):,} states on a uniform {ts[1]:g} s grid ({len(inside):,} file states in the window; the "
               f"grid sets the sampling); {interpolated:,} interpolated (cubic Hermite) between file states up to "
               f"{used_gap:g} s apart, interpolation error bound {bound:.3f} km")
    statement = (f"Screened slice: {_iso(ws)} – {_iso(we)} ({_dur(dur)}, {origin}) of a file covering "
                 f"{_iso(span0)} – {_iso(span1)} ({_dur((span1 - span0).total_seconds())}); {how}.")
    res.notes.insert(0, statement)
    res.trajectory = traj
    res.summary = {
        "states": len(ts), "duration_s": ts[-1], "max_gap_s": max(b - a for a, b in zip(ts, ts[1:])),
        "reference_epoch_utc": payload["reference_epoch_utc"],
        "object_name": meta.get("OBJECT_NAME"), "object_id": meta.get("OBJECT_ID"),
        "synthetic": traj.synthetic,
        "max_altitude_km": round(max(math.sqrt(sum(c * c for c in p.pos_eci_km)) for p in traj.points) - 6378.137, 1),
        "file": {"states": len(parsed), "usable_states": len(usable), "start_utc": _iso(parsed[0][1]),
                 "stop_utc": _iso(parsed[-1][1]), "usable_start_utc": _iso(span0), "usable_stop_utc": _iso(span1),
                 "reference_frame": frame, "time_system": tsys, "center_name": center,
                 "version": header.get("CCSDS_OEM_VERS")},
        "slice": {"start_utc": _iso(ws), "end_utc": _iso(we), "duration_s": round(dur, 3), "default": is_default,
                  "mode": mode, "states": len(ts), "file_states_in_window": len(inside),
                  "interpolated_states": interpolated, "max_file_gap_s": used_gap,
                  "interpolation_error_bound_km": round(bound, 4), "max_window_s": MAX_WINDOW_S,
                  "frame_conversion": conversion, "statement": statement},
    }
    res.ok = True
    return res
