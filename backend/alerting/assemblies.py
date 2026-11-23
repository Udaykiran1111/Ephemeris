"""Same-assembly exclusion for conjunction screening.

Two objects that are physically joined (station modules, docked vehicles)
separate by ~0 km in their element sets and would raise endless false
"conjunctions" (live data, Nov 2026: 136 of 140 conjunction alerts were
ISS-ISS / CSS-CSS module pairs). They are excluded by two rules; every
exclusion is counted and logged, never silently dropped.

1. Registry: catalogued modules of the same station (NORAD ids, verified
   against the live catalogue on 2026-11-24).
2. Co-moving: over the whole screening window the pair never separates by
   more than CO_MOVING_MAX_SEPARATION_KM and its relative speed never exceeds
   CO_MOVING_MAX_REL_SPEED_KMS. This covers docked visiting vehicles (Soyuz,
   Progress, Dragon, Cygnus, Shenzhou, Tianzhou, ...) without a list to
   maintain. Free-flying deployed objects separate quickly and stay screenable.
"""
from __future__ import annotations

from typing import Iterable

STATION_ASSEMBLIES: dict[str, frozenset[int]] = {
    # ZARYA, UNITY, ZVEZDA, DESTINY, NAUKA, POISK
    "ISS": frozenset({25544, 25575, 26400, 26700, 49044, 36086}),
    # TIANHE, WENTIAN, MENGTIAN
    "CSS": frozenset({48274, 53239, 54216}),
}
STATION_CORE_NORADS: frozenset[int] = frozenset().union(*STATION_ASSEMBLIES.values())

CO_MOVING_MAX_SEPARATION_KM = 1.0
CO_MOVING_MAX_REL_SPEED_KMS = 0.001   # 1 m/s


def registry_assembly(norad_a: int | None, norad_b: int | None) -> str | None:
    """Name of the station assembly both objects belong to, else None."""
    if norad_a is None or norad_b is None or norad_a == norad_b:
        return None
    for name, members in STATION_ASSEMBLIES.items():
        if norad_a in members and norad_b in members:
            return name
    return None


def is_co_moving(separations_km: Iterable[float], rel_speeds_kms: Iterable[float]) -> bool:
    """True when the pair stays rigidly together for the entire sampled window."""
    seps, speeds = list(separations_km), list(rel_speeds_kms)
    if not seps or len(seps) != len(speeds):
        return False
    return max(seps) <= CO_MOVING_MAX_SEPARATION_KM and max(speeds) <= CO_MOVING_MAX_REL_SPEED_KMS


def same_assembly_reason(norad_a: int | None, norad_b: int | None,
                         separations_km: Iterable[float] = (), rel_speeds_kms: Iterable[float] = ()) -> str | None:
    """'registry:ISS' / 'co_moving' / None."""
    name = registry_assembly(norad_a, norad_b)
    if name:
        return f"registry:{name}"
    if is_co_moving(separations_km, rel_speeds_kms):
        return "co_moving"
    return None
