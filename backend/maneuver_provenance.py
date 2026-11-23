"""Deterministic provenance for newly written inclination-rate alerts.

This module is deliberately independent from database access.  It turns the
two TLE rows already selected by the detector into a JSON-serializable record
that an auditor can later verify against immutable ``tle_history`` rows.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Mapping


PROVENANCE_SCHEMA_VERSION = "maneuver-provenance-v1"
MANEUVER_ALGORITHM_VERSION = "inclination-rate-v1"
HASH_ALGORITHM = "sha256"
RAW_TLE_HASH_FORMAT = "ephemeris-tle-lines-v1"
# OMM element sets (line1/line2 NULL) are hashed over canonical OMM JSON:
# sorted keys, compact separators, ASCII. See backend.elements.canonical_omm_json.
RAW_OMM_HASH_FORMAT = "ephemeris-omm-json-v1"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def raw_tle_hash(line1: str | None, line2: str | None) -> str | None:
    """Hash raw TLE lines using a versioned, unambiguous UTF-8 encoding."""
    if line1 is None or line2 is None:
        return None
    payload = f"{RAW_TLE_HASH_FORMAT}\x00{line1}\n{line2}"
    return _sha256_text(payload)


def _omm_dict(value: Any) -> dict | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = json.loads(value)
    return dict(value) if isinstance(value, Mapping) else None


def raw_omm_hash(omm: Any) -> str | None:
    """Hash an OMM record via its canonical JSON, with a versioned prefix."""
    fields = _omm_dict(omm)
    if fields is None:
        return None
    return _sha256_text(f"{RAW_OMM_HASH_FORMAT}\x00{_canonical_json(fields)}")


def element_set_hash(line1: str | None, line2: str | None, omm: Any) -> tuple[str | None, str | None, str | None]:
    """Return (element_format, hash_format, sha256) for one tle_history row.

    TLE lines take precedence when present (unchanged legacy hash). When the
    lines are NULL the row's canonical OMM JSON is hashed instead.
    """
    if line1 is not None and line2 is not None:
        return "TLE", RAW_TLE_HASH_FORMAT, raw_tle_hash(line1, line2)
    if omm is not None:
        return "OMM", RAW_OMM_HASH_FORMAT, raw_omm_hash(omm)
    return None, None, None


def canonical_configuration(
    *,
    threshold_deg_per_day: float,
    cooldown_days: int,
    history_window_days: int,
    minimum_gap_seconds_exclusive: int,
) -> dict[str, Any]:
    """Return every detector setting that affects pair selection or alerting."""
    return {
        "comparison_operator": ">=",
        "cooldown_days": cooldown_days,
        "history_window_days": history_window_days,
        "inclination_null_policy": "exclude_pair",
        "minimum_gap_seconds_exclusive": minimum_gap_seconds_exclusive,
        "pair_selection": "two_newest_tle_history_rows_by_epoch_desc",
        "rate_formula": "abs(current_inclination_deg - previous_inclination_deg) / elapsed_days",
        "threshold_deg_per_day": threshold_deg_per_day,
    }


def configuration_digest(configuration: Mapping[str, Any]) -> str:
    """Return a deterministic SHA-256 digest of canonical detector settings."""
    return _sha256_text(_canonical_json(dict(configuration)))


def comparison_key(
    *,
    entity_id: int,
    previous_tle_history_id: int | None,
    current_tle_history_id: int | None,
    algorithm_version: str,
    configuration_sha256: str,
) -> str | None:
    """Stable identity for one immutable comparison, excluding run timestamp/ID."""
    if previous_tle_history_id is None or current_tle_history_id is None:
        return None
    return _sha256_text(_canonical_json({
        "algorithm_version": algorithm_version,
        "configuration_sha256": configuration_sha256,
        "current_tle_history_id": current_tle_history_id,
        "entity_id": entity_id,
        "previous_tle_history_id": previous_tle_history_id,
    }))


def _row_value(row: Mapping[str, Any] | Any, name: str) -> Any:
    try:
        return row[name]
    except (KeyError, IndexError):
        return None


def _iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def build_maneuver_provenance(
    *,
    entity_id: int,
    norad_id: int | None,
    previous: Mapping[str, Any] | Any,
    current: Mapping[str, Any] | Any,
    elapsed_seconds: float | None,
    previous_inclination_deg: float | None,
    current_inclination_deg: float | None,
    rate_deg_per_day: float | None,
    threshold_deg_per_day: float,
    configuration: Mapping[str, Any],
    processing_timestamp: datetime,
    run_id: str,
    algorithm_version: str = MANEUVER_ALGORITHM_VERSION,
    source_revision: str | None = None,
) -> dict[str, Any]:
    """Build a JSONB-compatible provenance payload without changing alert logic.

    Missing fields are represented explicitly and downgrade provenance status
    rather than causing a guessed input pair to be recorded.
    """
    previous_id = _row_value(previous, "prev_tle_history_id")
    current_id = _row_value(current, "curr_tle_history_id")
    previous_epoch = _row_value(previous, "prev_epoch")
    current_epoch = _row_value(current, "curr_epoch")
    previous_line1 = _row_value(previous, "prev_line1")
    previous_line2 = _row_value(previous, "prev_line2")
    current_line1 = _row_value(current, "curr_line1")
    current_line2 = _row_value(current, "curr_line2")
    previous_omm = _row_value(previous, "prev_omm")
    current_omm = _row_value(current, "curr_omm")
    prev_fmt, prev_hash_fmt, prev_hash = element_set_hash(previous_line1, previous_line2, previous_omm)
    curr_fmt, curr_hash_fmt, curr_hash = element_set_hash(current_line1, current_line2, current_omm)

    source_revision = source_revision if source_revision is not None else os.getenv("EPHEMERIS_SOURCE_REVISION")
    config = dict(configuration)
    config_sha256 = configuration_digest(config)
    signed_delta = None
    if previous_inclination_deg is not None and current_inclination_deg is not None:
        signed_delta = float(current_inclination_deg) - float(previous_inclination_deg)

    warnings: list[str] = []
    required_values = {
        "previous_tle_history_id": previous_id,
        "current_tle_history_id": current_id,
        "previous_epoch": previous_epoch,
        "current_epoch": current_epoch,
        # An OMM row (NULL lines) satisfies the element requirement via its JSON.
        **({"previous_omm": previous_omm} if prev_fmt == "OMM" else
           {"previous_line1": previous_line1, "previous_line2": previous_line2}),
        **({"current_omm": current_omm} if curr_fmt == "OMM" else
           {"current_line1": current_line1, "current_line2": current_line2}),
        "elapsed_seconds": elapsed_seconds,
        "previous_inclination_deg": previous_inclination_deg,
        "current_inclination_deg": current_inclination_deg,
        "rate_deg_per_day": rate_deg_per_day,
    }
    missing = [name for name, value in required_values.items() if value is None]
    if missing:
        warnings.append("missing_required_provenance:" + ",".join(sorted(missing)))
    if source_revision is None:
        warnings.append("source_revision_unavailable")
    previous_source = _row_value(previous, "prev_source")
    current_source = _row_value(current, "curr_source")
    if previous_source and current_source and previous_source != current_source:
        warnings.append("input_sources_differ")

    status = "complete" if not missing else "incomplete"
    return {
        "schema_version": PROVENANCE_SCHEMA_VERSION,
        "provenance_status": status,
        "quality_warnings": warnings,
        "entity": {"entity_id": entity_id, "norad_id": norad_id},
        "inputs": {
            "previous": {
                "tle_history_id": previous_id,
                "epoch": _iso_utc(previous_epoch),
                "source": previous_source,
                "fetched_at": _iso_utc(_row_value(previous, "prev_fetched_at")),
                "raw_tle_hash_algorithm": HASH_ALGORITHM,
                "raw_tle_hash_format": RAW_TLE_HASH_FORMAT,
                "raw_tle_sha256": raw_tle_hash(previous_line1, previous_line2),
                "element_format": prev_fmt,
                "raw_element_hash_format": prev_hash_fmt,
                "raw_element_sha256": prev_hash,
            },
            "current": {
                "tle_history_id": current_id,
                "epoch": _iso_utc(current_epoch),
                "source": current_source,
                "fetched_at": _iso_utc(_row_value(current, "curr_fetched_at")),
                "raw_tle_hash_algorithm": HASH_ALGORITHM,
                "raw_tle_hash_format": RAW_TLE_HASH_FORMAT,
                "raw_tle_sha256": raw_tle_hash(current_line1, current_line2),
                "element_format": curr_fmt,
                "raw_element_hash_format": curr_hash_fmt,
                "raw_element_sha256": curr_hash,
            },
        },
        "calculation": {
            "elapsed_seconds": float(elapsed_seconds) if elapsed_seconds is not None else None,
            "previous_inclination_deg": float(previous_inclination_deg) if previous_inclination_deg is not None else None,
            "current_inclination_deg": float(current_inclination_deg) if current_inclination_deg is not None else None,
            "signed_inclination_delta_deg": signed_delta,
            "absolute_inclination_rate_deg_per_day": float(rate_deg_per_day) if rate_deg_per_day is not None else None,
            "threshold_deg_per_day": threshold_deg_per_day,
            "comparison_operator": ">=",
        },
        "algorithm": {
            "version": algorithm_version,
            "source_revision": source_revision,
        },
        "configuration": {
            "canonical": config,
            "sha256": config_sha256,
        },
        "comparison": {
            "key_algorithm": HASH_ALGORITHM,
            "key": comparison_key(
                entity_id=entity_id,
                previous_tle_history_id=previous_id,
                current_tle_history_id=current_id,
                algorithm_version=algorithm_version,
                configuration_sha256=config_sha256,
            ),
        },
        "processing": {
            "timestamp_utc": _iso_utc(processing_timestamp),
            "run_id": run_id,
        },
    }


def compose_maneuver_alert_detail(
    *,
    previous_inclination_deg: float,
    current_inclination_deg: float,
    rate_deg_per_day: float,
    days_elapsed: float,
    current_epoch: datetime,
    provenance: Mapping[str, Any],
) -> dict[str, Any]:
    """Preserve the legacy alert-detail contract and add a namespaced field."""
    return {
        "type": "inclination_change",
        "prev_inc_deg": round(previous_inclination_deg, 4),
        "curr_inc_deg": round(current_inclination_deg, 4),
        "inc_rate_deg_per_day": round(rate_deg_per_day, 4),
        "days_elapsed": round(days_elapsed, 3),
        "curr_epoch": _iso_utc(current_epoch),
        "provenance": dict(provenance),
    }
