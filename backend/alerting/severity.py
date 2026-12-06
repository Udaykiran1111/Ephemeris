"""Alert severity: one pure function, stored on the alert at write time.

Replaces the old ``trigger / threshold`` ratio (backend/alert_report.py and
backend/reports.py), which inverted conjunctions (a 0.1 km miss rated "Low")
and made stale catalog gaps "Critical".

Approved model (remediation Step 4, 2026-11-24):

| rule                  | severity                                                         |
|-----------------------|------------------------------------------------------------------|
| conjunction_risk      | CRITICAL  miss < 1 km;  HIGH  1 km <= miss <= 5 km               |
|                       | -> MEDIUM if either object's element set is > 3 days old at      |
|                       |    alert time, or its age is unknown ("stale data")              |
|                       | -> MEDIUM if both objects come from the same launch and their    |
|                       |    relative speed at closest approach <= 10 m/s                  |
|                       |    ("co-deployed cluster"; severity-v2, NOT suppressed)          |
| co_orbital_proximity  | HIGH; -> MEDIUM on the same stale-data rule as conjunctions     |
|                       |    (severity-v3) or for a co-deployed cluster                    |
| orbit_decay_anomaly   | HIGH when current perigee < 200 km, else MEDIUM                  |
| maneuver_detected     | MEDIUM (cap), labelled EXPERIMENTAL                              |
| catalog_gap           | INFO; superseded by the single ingestion status                  |

Default views show CRITICAL and HIGH only.
Conjunction-type alerts carry the label "TLE-based screening, not operational".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

SEVERITY_MODEL_VERSION = "severity-v3"
# v2 (2026-11-24): co-deployed cluster downgrade
# v3 (2026-11-24): stale-data downgrade also applies to co_orbital_proximity

CRITICAL, HIGH, MEDIUM, LOW, INFO = "critical", "high", "medium", "low", "info"
LEVELS = (CRITICAL, HIGH, MEDIUM, LOW, INFO)            # most -> least severe
RANK = {level: i for i, level in enumerate(LEVELS)}
DEFAULT_VISIBLE = (CRITICAL, HIGH)

CONJ_CRITICAL_BELOW_KM = 1.0
CONJ_HIGH_MAX_KM = 5.0
STALE_ELEMENT_AGE_DAYS = 3.0
DECAY_HIGH_BELOW_PERIGEE_KM = 200.0
# Rideshare clusters drift apart at a few m/s (live: 3-4 m/s for 2026-156);
# genuine crossing conjunctions are km/s.
CO_DEPLOYED_MAX_REL_SPEED_KMS = 0.010

SCREENING_LABEL = "TLE-based screening, not operational"
EXPERIMENTAL_MANEUVER_LABEL = "Experimental: inclination-change heuristic, not a validated maneuver detector"
# Every automated alert (conjunction, proximity, decay, maneuver) carries the screening label; maneuver alerts keep
# their "Experimental" wording after it (2026-12-06).
MANEUVER_LABEL = f"{SCREENING_LABEL}. {EXPERIMENTAL_MANEUVER_LABEL}"
CATALOG_GAP_LABEL = "Superseded by the ingestion status"

CONJUNCTION_RULES = ("conjunction_risk", "co_orbital_proximity")


@dataclass(frozen=True)
class Severity:
    level: str
    reason: str
    label: str | None = None
    experimental: bool = False
    model: str = SEVERITY_MODEL_VERSION


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # NaN -> None


def launch_key(international_designator: str | None) -> str | None:
    """'2026-156BD' -> '2026-156' (launch year + launch number)."""
    if not international_designator:
        return None
    d = str(international_designator).strip().upper()
    if len(d) < 8 or d[4] != "-" or not d[:4].isdigit() or not d[5:8].isdigit():
        return None
    return d[:8]


def co_deployed(launch_a: str | None, launch_b: str | None, rel_speed_kms: Any) -> str | None:
    """Reason text when both objects share a launch and drift slowly, else None."""
    ka, kb, v = launch_key(launch_a), launch_key(launch_b), _num(rel_speed_kms)
    if ka and ka == kb and v is not None and v <= CO_DEPLOYED_MAX_REL_SPEED_KMS:
        return f"co-deployed cluster: same launch {ka}, relative speed {v * 1000:.1f} m/s"
    return None


def classify(rule: str, trigger_value: Any, detail: Mapping[str, Any] | None = None,
             *, max_element_age_days: float | None = None,
             launch_a: str | None = None, launch_b: str | None = None,
             rel_speed_kms: float | None = None) -> Severity:
    """Severity for one alert.

    ``max_element_age_days``: for conjunction rules, the older of the two
    objects' element-set ages at the time the alert was computed (element
    sets actually available then).
    ``launch_a/launch_b``: international designators; ``rel_speed_kms``: relative
    speed at closest approach. Together they drive the co-deployed downgrade.
    """
    detail = detail or {}
    cluster = co_deployed(launch_a, launch_b, rel_speed_kms) if rule in CONJUNCTION_RULES else None

    if rule == "conjunction_risk":
        d = _num(trigger_value)
        if d is None:
            return Severity(MEDIUM, "miss distance missing", SCREENING_LABEL)
        if d < CONJ_CRITICAL_BELOW_KM:
            base, why = CRITICAL, f"sampled miss {d:.3f} km < {CONJ_CRITICAL_BELOW_KM:g} km"
        elif d <= CONJ_HIGH_MAX_KM:
            base, why = HIGH, f"sampled miss {d:.3f} km within {CONJ_CRITICAL_BELOW_KM:g}-{CONJ_HIGH_MAX_KM:g} km"
        else:
            return Severity(LOW, f"sampled miss {d:.3f} km > {CONJ_HIGH_MAX_KM:g} km", SCREENING_LABEL)
        age = _num(max_element_age_days)
        downgrades = []
        if age is None:
            downgrades.append("stale data: element-set age unknown")
        elif age > STALE_ELEMENT_AGE_DAYS:
            downgrades.append(f"stale data: element set {age:.1f} d old > {STALE_ELEMENT_AGE_DAYS:g} d")
        if cluster:
            downgrades.append(cluster)
        if downgrades:
            return Severity(MEDIUM, "; ".join(downgrades) + f" (would be {base}; {why})", SCREENING_LABEL)
        return Severity(base, why, SCREENING_LABEL)

    if rule == "co_orbital_proximity":
        why = "close approach coinciding with a recent detected maneuver; analyst review required"
        age = _num(max_element_age_days)
        downgrades = []
        if age is None:
            downgrades.append("stale data: element-set age unknown")
        elif age > STALE_ELEMENT_AGE_DAYS:
            downgrades.append(f"stale data: element set {age:.1f} d old > {STALE_ELEMENT_AGE_DAYS:g} d")
        if cluster:
            downgrades.append(cluster)
        if downgrades:
            return Severity(MEDIUM, "; ".join(downgrades) + f" (would be high; {why})", SCREENING_LABEL)
        return Severity(HIGH, why, SCREENING_LABEL)

    if rule == "orbit_decay_anomaly":
        perigee = _num(detail.get("curr_perigee_km"))
        if perigee is None:
            return Severity(MEDIUM, "decay rate above threshold; current perigee unknown", SCREENING_LABEL)
        if perigee < DECAY_HIGH_BELOW_PERIGEE_KM:
            return Severity(HIGH, f"perigee {perigee:.1f} km < {DECAY_HIGH_BELOW_PERIGEE_KM:g} km", SCREENING_LABEL)
        return Severity(MEDIUM, f"perigee {perigee:.1f} km >= {DECAY_HIGH_BELOW_PERIGEE_KM:g} km", SCREENING_LABEL)

    if rule == "maneuver_detected":
        return Severity(MEDIUM, "experimental detector; severity capped at medium",
                        MANEUVER_LABEL, experimental=True)

    if rule == "catalog_gap":
        return Severity(INFO, "per-object catalog gaps are reported as one ingestion status", CATALOG_GAP_LABEL)

    return Severity(LOW, f"unrecognised rule {rule!r}")


def at_least(level: str, minimum: str) -> bool:
    """True when ``level`` is as severe as, or more severe than, ``minimum``."""
    return RANK.get(level, len(LEVELS)) <= RANK[minimum]


def display_severity(rule: str, trigger_value: Any, detail: Mapping[str, Any] | None,
                     stored_level: str | None = None) -> str:
    """Title-cased severity for reports: the stored value, else computed by classify().

    Never derived from trigger/threshold ratios.
    """
    detail = detail or {}
    level = stored_level or classify(rule, trigger_value, detail,
                                     max_element_age_days=detail.get("max_element_age_days")).level
    return level.capitalize()
