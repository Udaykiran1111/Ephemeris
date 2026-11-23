"""Dependency-free offline checks for frozen Phase 3 maneuver-pair fixtures.

This module intentionally does not import the production detector.  It encodes
only the published inclination-rate formula and pair-level grouping needed to
make the historical fixture behavior independently checkable.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable


SECONDS_PER_DAY = 86_400.0


def inclination_delta_deg(pair: dict[str, Any]) -> float:
    """Return current-minus-previous inclination in degrees."""
    return float(pair["current"]["inclination_deg"]) - float(pair["previous"]["inclination_deg"])


def inclination_rate_deg_per_day(pair: dict[str, Any]) -> float:
    """Recompute abs(delta inclination) / elapsed days from a frozen pair."""
    elapsed_seconds = float(pair["expected"]["elapsed_seconds"])
    if elapsed_seconds <= 0:
        raise ValueError("elapsed_seconds must be positive")
    return abs(inclination_delta_deg(pair)) / (elapsed_seconds / SECONDS_PER_DAY)


def exceeds_threshold(rate_deg_per_day: float, threshold_deg_per_day: float) -> bool:
    """Match the existing detector's inclusive >= threshold comparison."""
    return rate_deg_per_day >= threshold_deg_per_day


def pair_level_alerts(cases: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group alert rows by the immutable offline pair key, not by alert row."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        grouped[case["pair_key"]].extend(case.get("alert_records", []))
    return dict(grouped)


def recoverable_pair(exception: dict[str, Any]) -> bool:
    """Explicit guard for alerts that lack sufficient TLE-pair provenance."""
    return bool(exception.get("pair_recoverable", False))


def tle_checksum_ok(line: str) -> bool:
    """Validate the standard 69-character TLE checksum without external packages."""
    if len(line) != 69 or not line[-1].isdigit():
        return False
    checksum = sum(int(char) if char.isdigit() else 1 if char == "-" else 0 for char in line[:68])
    return checksum % 10 == int(line[-1])
