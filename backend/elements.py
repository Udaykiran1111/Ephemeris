"""Element-set access shared by every consumer (TLE or CCSDS OMM).

A ``tle_history`` row stores either classic TLE lines (``element_format='TLE'``)
or a CelesTrak GP record in OMM JSON form (``element_format='OMM'``, with
``line1``/``line2`` NULL). Nothing outside this module should call
``Satrec.twoline2rv`` or read ``line1``/``line2`` to build a propagator.

OMM is required for catalogue numbers above 99999, which the TLE format cannot
represent. Both paths initialise the same SGP4 implementation (WGS-72, 'i' mode)
and produce TEME states.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any, Mapping

from sgp4.api import Satrec
from sgp4 import omm as sgp4_omm

EARTH_RADIUS_KM = 6378.137
MU_EARTH = 398600.4418  # km^3/s^2

# Fields sgp4.omm.initialize reads. A record missing any of them is rejected.
OMM_REQUIRED_FIELDS = (
    "OBJECT_ID", "EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION",
    "RA_OF_ASC_NODE", "ARG_OF_PERICENTER", "MEAN_ANOMALY", "EPHEMERIS_TYPE",
    "CLASSIFICATION_TYPE", "NORAD_CAT_ID", "ELEMENT_SET_NO", "REV_AT_EPOCH",
    "BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT",
)

OMM_HASH_FORMAT = "ephemeris-omm-json-v1"


class ElementSetError(ValueError):
    """The row carries no usable element set."""


def _get(rec: Mapping[str, Any] | Any, key: str) -> Any:
    try:
        return rec[key]
    except (KeyError, IndexError, TypeError):
        return None


def omm_from_record(rec: Mapping[str, Any] | Any) -> dict | None:
    """Return the OMM dict from a row (asyncpg may hand jsonb back as text)."""
    raw = _get(rec, "omm")
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise ElementSetError("omm column is not a JSON object")
    return raw


def normalize_omm_epoch(epoch: str) -> str:
    """sgp4.omm requires 'YYYY-MM-DDTHH:MM:SS.ffffff' (no zone, fraction present)."""
    e = str(epoch).strip()
    if e.endswith("Z"):
        e = e[:-1]
    if "+" in e[10:]:
        e = e[: 10 + e[10:].index("+")]
    if "." not in e[10:]:
        e = e + ".000000"
    return e


def validate_omm(fields: Mapping[str, Any]) -> list[str]:
    """Return a list of problems (empty == valid). Never guesses missing values."""
    problems = [f"missing:{k}" for k in OMM_REQUIRED_FIELDS if fields.get(k) in (None, "")]
    if problems:
        return problems
    try:
        datetime.strptime(normalize_omm_epoch(fields["EPOCH"]), "%Y-%m-%dT%H:%M:%S.%f")
    except ValueError:
        problems.append("bad:EPOCH")
    for k in ("MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE",
              "ARG_OF_PERICENTER", "MEAN_ANOMALY", "BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT"):
        try:
            v = float(fields[k])
            if not math.isfinite(v):
                problems.append(f"nonfinite:{k}")
        except (TypeError, ValueError):
            problems.append(f"bad:{k}")
    if not problems:
        if not (0.0 <= float(fields["ECCENTRICITY"]) < 1.0):
            problems.append("range:ECCENTRICITY")
        if float(fields["MEAN_MOTION"]) <= 0.0:
            problems.append("range:MEAN_MOTION")
        try:
            if int(fields["NORAD_CAT_ID"]) <= 0:
                problems.append("range:NORAD_CAT_ID")
        except (TypeError, ValueError):
            problems.append("bad:NORAD_CAT_ID")
    return problems


def satrec_from_omm(fields: Mapping[str, Any]) -> Satrec:
    problems = validate_omm(fields)
    if problems:
        raise ElementSetError("invalid OMM: " + ",".join(problems))
    f = dict(fields)
    f["EPOCH"] = normalize_omm_epoch(f["EPOCH"])
    sat = Satrec()
    sgp4_omm.initialize(sat, f)
    return sat


def satrec_from_record(rec: Mapping[str, Any] | Any) -> Satrec:
    """Build a Satrec from a row carrying either OMM JSON or TLE lines."""
    fmt = _get(rec, "element_format")
    fields = omm_from_record(rec)
    if fields is not None and fmt in (None, "OMM"):
        return satrec_from_omm(fields)
    line1, line2 = _get(rec, "line1"), _get(rec, "line2")
    if line1 and line2:
        return Satrec.twoline2rv(line1, line2)
    if fields is not None:
        return satrec_from_omm(fields)
    raise ElementSetError("row has neither OMM JSON nor TLE lines")


def has_elements(rec: Mapping[str, Any] | Any) -> bool:
    return bool((_get(rec, "line1") and _get(rec, "line2")) or _get(rec, "omm"))


def elements_from_satrec(sat: Satrec) -> dict:
    """Human-readable mean elements derived from an initialised Satrec."""
    mean_motion_rev_per_day = sat.no_kozai * (1440.0 / (2 * math.pi))
    semi_major_axis_km = (MU_EARTH / (sat.no_kozai / 60.0) ** 2) ** (1 / 3)
    ecc = sat.ecco
    return {
        "inclination_deg": math.degrees(sat.inclo),
        "eccentricity": ecc,
        "raan_deg": math.degrees(sat.nodeo),
        "arg_perigee_deg": math.degrees(sat.argpo),
        "mean_anomaly_deg": math.degrees(sat.mo),
        "mean_motion_rev_per_day": mean_motion_rev_per_day,
        "bstar": sat.bstar,
        "apogee_km": semi_major_axis_km * (1 + ecc) - EARTH_RADIUS_KM,
        "perigee_km": semi_major_axis_km * (1 - ecc) - EARTH_RADIUS_KM,
        "epoch": sat.jdsatepoch + sat.jdsatepochF,  # Julian date
    }


def epoch_datetime(sat: Satrec) -> datetime:
    """Element-set epoch as an aware UTC datetime."""
    jd = sat.jdsatepoch + sat.jdsatepochF
    return datetime.fromtimestamp((jd - 2440587.5) * 86400.0, tz=timezone.utc)


def canonical_omm_json(fields: Mapping[str, Any]) -> str:
    """Deterministic text form of an OMM record (sorted keys, compact, ASCII).

    Values are hashed as parsed JSON values, so a record read back from jsonb
    canonicalises identically to the record as received.
    """
    return json.dumps(dict(fields), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def international_designator(rec: Mapping[str, Any] | Any) -> str | None:
    """COSPAR id: OMM OBJECT_ID, else derived from TLE line 1 columns 10-17."""
    fields = omm_from_record(rec)
    if fields and fields.get("OBJECT_ID"):
        return str(fields["OBJECT_ID"])
    line1 = _get(rec, "line1")
    if not line1:
        return None
    raw = line1[9:17].strip()
    if len(raw) < 5:
        return None
    yy = int(raw[0:2])
    year = 1900 + yy if yy >= 57 else 2000 + yy
    return f"{year}-{raw[2:]}"


def rev_at_epoch(rec: Mapping[str, Any] | Any) -> int | None:
    fields = omm_from_record(rec)
    if fields and fields.get("REV_AT_EPOCH") not in (None, ""):
        return int(fields["REV_AT_EPOCH"])
    line2 = _get(rec, "line2")
    if line2:
        try:
            return int(line2[63:68].strip())
        except ValueError:
            return None
    return None


# --- Republished element sets (docs/internal/iss_duplicate_element_sets.md, owner-approved 2026-12-06) ---------------------
# CelesTrak sometimes republishes the SAME element set (same ELEMENT_SET_NO and REV_AT_EPOCH) at TLE precision a few
# hours later; the epoch then moves by one 8-decimal day-fraction step (0.864 ms; largest seen 1.73 ms), so the
# (entity_id, epoch) key does not catch it. Such a copy is skipped on ingest and collapsed on read. Rows are never
# modified. Both identity numbers must be present and equal: if either is missing or differs, it is a new set.
REPUBLISH_TOLERANCE_S = 0.002


def set_identity(omm: Mapping[str, Any] | str | None) -> tuple[int, int] | None:
    """(ELEMENT_SET_NO, REV_AT_EPOCH) of an OMM record, or None when either is missing or not an integer."""
    if isinstance(omm, str):
        try:
            omm = json.loads(omm)
        except ValueError:
            return None
    if not isinstance(omm, Mapping):
        return None
    try:
        set_no, rev = omm.get("ELEMENT_SET_NO"), omm.get("REV_AT_EPOCH")
        if set_no in (None, "") or rev in (None, ""):
            return None
        return int(str(set_no).strip()), int(str(rev).strip())
    except (TypeError, ValueError):
        return None


def is_republished(epoch_a: datetime, identity_a: tuple[int, int] | None,
                   epoch_b: datetime, identity_b: tuple[int, int] | None) -> bool:
    """True only when both identities are known and equal and the epochs are within 2 ms."""
    if identity_a is None or identity_b is None or identity_a != identity_b:
        return False
    return abs((epoch_a - epoch_b).total_seconds()) <= REPUBLISH_TOLERANCE_S


def collapse_republished(rows: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """One point per element set for rows sorted by epoch ascending (one entity): a row that republishes the
    previously kept row is dropped (the earlier-epoch copy is kept). Rows need 'epoch' and 'set_no'/'rev'."""
    out: list[Mapping[str, Any]] = []
    last_epoch, last_id = None, None
    for r in rows:
        ident = set_identity({"ELEMENT_SET_NO": r.get("set_no"), "REV_AT_EPOCH": r.get("rev")})
        if last_epoch is not None and is_republished(r["epoch"], ident, last_epoch, last_id):
            continue
        out.append(r)
        last_epoch, last_id = r["epoch"], ident
    return out
