"""
Provided-trajectory screening, OEM-first Plan tab (Step 8c).

One customer-supplied TEME ephemeris (Provided Trajectory V1) is screened against
the public catalogue at exactly its reference epoch. The launch time is locked:
an absolute state sequence cannot be shifted to another liftoff time and remain a
physically valid trajectory.

Order of work, so a verdict is never shown without its data context:
  1. catalogue freshness (ingestion status; element-set ages of the objects that
     can reach the trajectory's altitude band) — a STALE catalogue stops here;
  2. sampled screening at the supplied states (no interpolation between them);
  3. verdict: CLEAR | CLOSE_APPROACH | CANNOT_SCREEN.

CLEAR is worded as "no qualifying encounter in the available catalogue at this
sampling resolution" — never "safe" or "cleared". No database writes: the
screen passes conn=None, so no case escalation or precedent lookup happens.

Verdict order (owner decision, Step 8c-4; the 14-day rule is unchanged and nothing
is excluded):
  1. CLOSE_APPROACH — an approach inside the screening radius by an object whose
     element set is resolved (<= 14 d old, readable, epoch not after the screen,
     propagates at every sample).
  2. CANNOT_SCREEN — any in-band object is unresolved (stale > 14 d, epoch after the
     screen, unreadable epoch, or fails to propagate), or the screen itself failed.
  3. CLEAR — only when no in-band object is unresolved.
Unresolved objects are still screened; their approaches are listed separately as
"stale elements - low confidence" and never set the verdict on their own.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.plan.conjunction import (
    CONFIDENCE_SCREENING_MULTIPLIER,
    MAX_SCREENABLE_TLE_AGE_DAYS,
    evaluate_launch_conjunctions,
    get_sat_epoch_dt_from_rec,
    prefilter_catalog_by_altitude,
)
from backend.data_scope import SHARED, scoped
from backend.plan.models import LaunchPlanRequest, ProvidedTrajectory
from backend.plan.radius_model import CAP_LABEL, UNBOUNDED_LABEL, radius_v3
from backend.plan.trajectory import build_trajectory
from backend.plan.wording import honesty_fields

CLEAR_STATEMENT = "No qualifying encounter in the available catalogue at this sampling resolution"
SCREENING_LABEL = "TLE-based screening, not operational"
LAUNCH_TIME_LOCK_REASON = (
    "Launch time is locked to the trajectory's reference epoch. A provided TEME ephemeris is an absolute "
    "sequence of states; shifting it to another liftoff time would not describe a physically valid "
    "trajectory, so it is screened only at the time it was generated for."
)
CURRENT_ELEMENT_AGE_DAYS = 3.0
BASE_RADIUS_KM = 50.0          # evaluate_launch_conjunctions threshold_km
ENCOUNTER_LIST_CAP = 25
STATE_LABELS = {"OK": "Ingestion current", "DEGRADED": "Ingestion degraded", "STALE": "Ingestion stale"}
# A note written for the multi-candidate machine flow; it does not apply when the
# launch time is locked to the reference epoch.
_SWEEP_NOTE_PREFIX = "Candidate launch times shift only the screening timestamps"


async def fetch_screening_catalog(conn: Any, scope: str = SHARED) -> list[dict]:
    """Newest usable element set per object, with decay_date so decayed objects can be excluded."""
    rows = await scoped(conn, scope).fetch(
        """
        SELECT DISTINCT ON (e.id) e.id AS entity_id, e.norad_id, e.name, e.object_type, e.decay_date,
               e.last_seen, th.line1, th.line2, th.element_format, th.omm, th.source AS element_source
        FROM entities e
        JOIN __ELEMENTS__ th ON th.entity_id = e.id
        WHERE (th.line1 IS NOT NULL AND th.line2 IS NOT NULL) OR th.omm IS NOT NULL
        ORDER BY e.id, th.epoch DESC
        """
    )
    return [dict(r) for r in rows]


NO_ELEMENTS_SQL = """
SELECT count(*) FROM entities e
WHERE (e.decay_date IS NULL OR e.decay_date >= $1::date)
  AND NOT EXISTS (SELECT 1 FROM __ELEMENTS__ t WHERE t.entity_id = e.id)
"""


async def fetch_no_element_count(conn: Any, at: datetime, scope: str = SHARED) -> int:
    """Catalogued objects not decayed before `at` that have no usable element set: they cannot be
    propagated, so no screen can include them (Step 14)."""
    return int(await scoped(conn, scope).fetchval(NO_ELEMENTS_SQL, at.astimezone(timezone.utc).date()))


def no_elements_sentence(n: int | None) -> str | None:
    if not n:
        return None
    return (f"Not screened: {n:,} catalogued object(s) not decayed by the launch time have no element set in "
            "Ephemeris, so their positions are unknown and they are not part of this result.")


async def fetch_feed_context(conn: Any) -> dict:
    """Which CelesTrak element-set feeds Ephemeris fetches, and since when (staged pipeline only).

    Feed membership evidence: the pipeline upserts every valid feed record with
    entities.last_seen = now() (duplicates included). The legacy loaders that also set
    last_seen are disabled (Step 1), and the SATCAT stage never sets it. So
    last_seen >= the first pipeline fetch means "was in a feed Ephemeris fetched".
    """
    rows = await conn.fetch(
        """
        SELECT feed_group, min(started_at) AS first_fetch, max(finished_at) AS last_success
        FROM ingestion_runs
        WHERE element_format IS NOT NULL AND feed_group IS NOT NULL
          AND stage = 'normalize' AND status = 'success'
        GROUP BY feed_group ORDER BY feed_group
        """
    )
    return {"groups": [r["feed_group"] for r in rows],
            "since": min((r["first_fetch"] for r in rows), default=None)}


def sampling_summary(trajectory: ProvidedTrajectory) -> dict:
    ts = [p.t_sec for p in trajectory.points]
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    return {
        "points": len(ts),
        "duration_s": ts[-1],
        "max_gap_s": max(gaps) if gaps else 0.0,
        "interpolation": "none — screened at the supplied states only",
    }


def co_moving_with(primary: dict, candidates: list[dict], epoch: datetime, t_sec: list[float]) -> list[dict]:
    """Catalogue objects that stay within 1 km and 1 m/s of `primary` for the WHOLE slice (the existing rule,
    backend.alerting.assemblies.is_co_moving). Both sides are propagated with SGP4 from their element sets, so the
    comparison is like for like (the OEM-versus-SGP4 difference does not enter). Objects that do not propagate are
    never excluded."""
    import numpy as np
    from sgp4.api import SatrecArray, jday
    from backend.alerting.assemblies import CO_MOVING_MAX_SEPARATION_KM, is_co_moving
    from backend.elements import satrec_from_record
    if not t_sec:
        return []
    jd0, fr0 = jday(epoch.year, epoch.month, epoch.day, epoch.hour, epoch.minute, epoch.second + epoch.microsecond / 1e6)
    fr = fr0 + np.asarray(t_sec, dtype=float) / 86400.0
    jd = np.full_like(fr, jd0)
    try:
        sat0 = satrec_from_record(primary)
    except Exception:
        return []
    e0, r0, v0 = SatrecArray([sat0]).sgp4(jd, fr)
    if e0.any():
        return []
    recs, sats = [], []
    for rec in candidates:
        try:
            sats.append(satrec_from_record(rec)); recs.append(rec)
        except Exception:
            continue
    if not sats:
        return []
    e1, r1, _ = SatrecArray(sats).sgp4(jd[:1], fr[:1])                      # quick test at the first time
    near = [i for i in range(len(sats)) if e1[i, 0] == 0
            and np.linalg.norm(r1[i, 0] - r0[0, 0]) <= CO_MOVING_MAX_SEPARATION_KM]
    out = []
    for i in near:
        e, r, v = SatrecArray([sats[i]]).sgp4(jd, fr)
        if e.any():
            continue
        if is_co_moving(np.linalg.norm(r[0] - r0[0], axis=1), np.linalg.norm(v[0] - v0[0], axis=1)):
            out.append(recs[i])
    return out


def self_exclusion(catalog: list[dict], object_id: str | None, comment_norad: int | None = None,
                   trajectory: ProvidedTrajectory | None = None) -> tuple[list[dict], dict | None]:
    """Remove the screened object itself from the catalogue (it would 'conjunct' with its own track).

    Matched by the OEM OBJECT_ID against each object's international designator (OMM OBJECT_ID or TLE line 1),
    or by a NORAD id named in an OEM COMMENT. For a crewed station, the catalogued modules of the same assembly
    (backend.alerting.assemblies registry) are excluded too. Every exclusion is listed; nothing else is removed.
    With `trajectory`, objects co-moving with the matched object for the whole slice (docked visiting vehicles:
    within 1 km and 1 m/s throughout) are excluded too and named; nothing else is excluded."""
    from backend.alerting.assemblies import STATION_ASSEMBLIES
    from backend.elements import international_designator
    from backend.plan.oem import normalize_designator
    want = normalize_designator(object_id)
    matched = []
    for rec in catalog:
        hit_id = want is not None and normalize_designator(international_designator(rec)) == want
        hit_norad = comment_norad is not None and rec.get("norad_id") == comment_norad
        if hit_id or hit_norad:
            matched.append(rec)
    if not matched:
        return catalog, None
    ids = {r["norad_id"] for r in matched}
    assembly, members = None, set()
    for name, group in STATION_ASSEMBLIES.items():
        if ids & group:
            assembly, members = name, set(group) - ids
    by_norad = {r["norad_id"]: r for r in catalog}
    module_rows = [by_norad[n] for n in sorted(members) if n in by_norad]
    excluded = ids | {r["norad_id"] for r in module_rows}
    comoving_rows: list[dict] = []
    if trajectory is not None:
        epoch = trajectory.reference_epoch_utc.astimezone(timezone.utc)
        comoving_rows = co_moving_with(matched[0], [r for r in catalog if r["norad_id"] not in excluded],
                                       epoch, [p.t_sec for p in trajectory.points])
        excluded |= {r["norad_id"] for r in comoving_rows}
    keep = [r for r in catalog if r["norad_id"] not in excluded]
    how = f"OEM OBJECT_ID {object_id}" if want else f"NORAD {comment_norad} named in an OEM COMMENT"
    first = matched[0]
    statement = (f"Excluded: {first.get('name') or 'NORAD ' + str(first['norad_id'])} (NORAD {first['norad_id']}) is "
                 f"the screened object (matched by {how}).")
    if module_rows:
        statement += (f" Also excluded, same {assembly} assembly (registry): "
                      + ", ".join(f"{r.get('name') or '?'} ({r['norad_id']})" for r in module_rows) + ".")
    first_name = first.get("name") or f"NORAD {first['norad_id']}"
    if comoving_rows:
        statement += (f" Excluded, co-moving with {first_name}: "
                      + ", ".join(f"{r.get('name') or '?'} ({r['norad_id']})" for r in comoving_rows)
                      + " (within 1 km and 1 m/s for the whole screened slice).")
    return keep, {"statement": statement, "norad_ids": sorted(excluded), "matched_by": how,
                  "objects": [{"norad_id": r["norad_id"], "name": r.get("name"),
                               "reason": "screened object" if r["norad_id"] in ids else f"same {assembly} assembly"}
                              for r in matched + module_rows]
                             + [{"norad_id": r["norad_id"], "name": r.get("name"), "reason": f"co-moving with {first_name}"}
                                for r in comoving_rows]}


def exclude_decayed(catalog: list[dict], at: datetime) -> tuple[list[dict], int]:
    """Objects whose SATCAT decay date is before the screening date are not in orbit then."""
    kept, dropped = [], 0
    for rec in catalog:
        decay = rec.get("decay_date")
        if decay is not None and decay < at.date():
            dropped += 1
        else:
            kept.append(rec)
    return kept, dropped


def element_age_summary(records: list[dict], at: datetime) -> dict:
    current = aging = stale = future = unreadable = 0
    max_age = None
    for rec in records:
        epoch = get_sat_epoch_dt_from_rec(rec)
        if epoch is None:
            unreadable += 1
            continue
        age = (at - epoch).total_seconds() / 86400.0
        if age < 0:
            future += 1
            continue
        max_age = age if max_age is None else max(max_age, age)
        if age <= CURRENT_ELEMENT_AGE_DAYS:
            current += 1
        elif age <= MAX_SCREENABLE_TLE_AGE_DAYS:
            aging += 1
        else:
            stale += 1
    return {
        "objects_in_altitude_band": len(records),
        "current_le_3d": current,
        "aging_3_to_14d": aging,
        "stale_over_14d": stale,
        "epoch_after_screen_time": future,
        "unreadable_epoch": unreadable,
        "max_age_days": None if max_age is None else round(max_age, 2),
    }


UNRESOLVED_LIST_CAP = 500


def _in_feed(rec: dict, feeds: dict) -> bool:
    seen, since = rec.get("last_seen"), feeds.get("since")
    return bool(seen and since and seen >= since)


def unresolved_objects(report, band: list[dict], at: datetime, feeds: dict,
                       max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS, radius_model=None) -> list[dict]:
    """One row per in-band object that blocks a CLEAR verdict, with the reason."""
    by_norad = {r["norad_id"]: r for r in band}
    groups = ", ".join(feeds.get("groups") or []) or "none"
    categories = (
        (report.stale_norads, "stale_over_14d"),
        (report.future_epoch_norads, "epoch_after_screen"),
        (report.unreadable_epoch_norads, "unreadable_epoch"),
        (report.unpropagated_norads, "does_not_propagate"),
        (getattr(report, "cannot_bound_norads", []), "cannot_bound_position"),
        (getattr(report, "radius_cap_norads", []), "radius_over_300_km"),
    )
    seen: dict[int, dict] = {}
    for norads, category in categories:
        for n in norads:
            rec = by_norad.get(n, {"norad_id": n})
            epoch = get_sat_epoch_dt_from_rec(rec) if "line1" in rec or "omm" in rec else None
            in_feed = _in_feed(rec, feeds)
            row = seen.setdefault(n, {
                "norad_id": n, "name": rec.get("name"), "object_type": rec.get("object_type"),
                "last_epoch": epoch.isoformat().replace("+00:00", "Z") if epoch else None,
                "age_days": round((at - epoch).total_seconds() / 86400.0, 1) if epoch else None,
                "in_fetched_feed": in_feed, "categories": [],
            })
            row["categories"].append(category)
    for row in seen.values():
        cats = row["categories"]
        parts = []
        if "cannot_bound_position" in cats:
            cause = None
            if radius_model is not None and row["norad_id"] in by_norad:
                cause = radius_model.info(by_norad[row["norad_id"]]).unbounded
            parts.append(UNBOUNDED_LABEL + (f" ({cause})" if cause else ""))
        if "radius_over_300_km" in cats:
            parts.append(CAP_LABEL + (f" (element set {row['age_days']:g} d old)" if row["age_days"] is not None else ""))
        if "stale_over_14d" in cats:
            parts.append(f"newest element set is older than {max_age_days:g} days")
        if "epoch_after_screen" in cats:
            parts.append("element-set epoch is after the screen time")
        if "unreadable_epoch" in cats:
            parts.append("element-set epoch cannot be read")
        if "does_not_propagate" in cats:
            parts.append("element set does not propagate to every sample (SGP4 error)")
        if "stale_over_14d" in cats or not ({"cannot_bound_position", "radius_over_300_km"} & set(cats)):
            if row["in_fetched_feed"]:
                parts.append("it is in a CelesTrak feed Ephemeris fetches, which publishes nothing newer")
            else:
                parts.append(f"it is not in any CelesTrak group Ephemeris fetches ({groups})")
        text = "; ".join(parts)
        row["reason"] = text[0].upper() + text[1:] + "."
    return sorted(seen.values(), key=lambda r: (-(r["age_days"] or 0), r["norad_id"]))


def category_counts(unresolved: list[dict]) -> dict:
    """Objects per unresolved category over the FULL list (the listed rows are capped); one object can be in several."""
    out: dict[str, int] = {}
    for u in unresolved:
        for c in u["categories"]:
            out[c] = out.get(c, 0) + 1
    return dict(sorted(out.items()))


def cannot_be_clear_banner(unresolved: list[dict], max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS) -> str | None:
    if not unresolved:
        return None
    stale = [u for u in unresolved if "stale_over_14d" in u["categories"]]
    nothing_newer = [u for u in stale if u["in_fetched_feed"]]
    unbounded = [u for u in unresolved if "cannot_bound_position" in u["categories"] and u not in stale]
    capped = [u for u in unresolved if "radius_over_300_km" in u["categories"] and u not in stale and u not in unbounded]
    other = len(unresolved) - len(stale) - len(unbounded) - len(capped)
    parts = []
    if stale:
        parts.append(f"{len(stale)} object(s) have element sets older than {max_age_days:g} days; for "
                     f"{len(nothing_newer)} of them the CelesTrak feeds Ephemeris fetches publish nothing newer")
    if unbounded:
        parts.append(f"{len(unbounded):,} object(s) are {UNBOUNDED_LABEL}")
    if capped:
        parts.append(f"{len(capped):,} object(s): {CAP_LABEL}")
    if other:
        parts.append(f"{other} other object(s) are unresolved (epoch after the screen, unreadable, or not propagating)")
    return "Cannot be CLEAR: " + "; ".join(parts) + "."


async def screen_provided_trajectory(
    trajectory: ProvidedTrajectory,
    catalog: list[dict],
    ingestion: dict,
    name: str = "provided-trajectory",
    feeds: dict | None = None,
    no_elements: int | None = None,
    radius_model=None,
    max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS,
) -> dict:
    ctx = prepare_screen(trajectory, catalog, ingestion, name=name, feeds=feeds, no_elements=no_elements,
                         radius_model=radius_model, max_age_days=max_age_days)
    if ctx["result"].get("outcome") == "CANNOT_SCREEN":          # freshness gate already decided
        return ctx["result"]
    # 2. Sampled screen over ALL in-band objects (no DB side effects: conn=None).
    report = await evaluate_launch_conjunctions(conn=None, timeline=ctx["timeline"], catalog=ctx["in_orbit"],
                                                threshold_km=BASE_RADIUS_KM, radius_model=ctx["radius_model"],
                                                max_age_days=max_age_days)
    return finish_screen(ctx, report)


def _chart_track(trajectory: ProvidedTrajectory, epoch: datetime) -> list[dict]:
    """Downsampled ground track / altitude / speed for the Plan charts (backend.plan.chart_data)."""
    from backend.plan.chart_data import track_from_teme
    pts = trajectory.points
    return track_from_teme(epoch, [p.t_sec for p in pts], [p.pos_eci_km for p in pts], [p.vel_eci_kms for p in pts])


def prepare_screen(
    trajectory: ProvidedTrajectory,
    catalog: list[dict],
    ingestion: dict,
    name: str = "provided-trajectory",
    feeds: dict | None = None,
    no_elements: int | None = None,
    radius_model=None,
    max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS,
) -> dict:
    """Everything before the conjunction report: timeline, decayed exclusion, band, freshness, result
    skeleton, and the freshness gate. Shared with the Plan V2 sweep engine (B5).

    radius_model: None = radius-v3 (owner decision D5, default); RADIUS_V2 reproduces the previous rule."""
    feeds = feeds or {"groups": [], "since": None}
    radius_model = radius_model or radius_v3()
    epoch = trajectory.reference_epoch_utc.astimezone(timezone.utc)
    timeline = build_trajectory(LaunchPlanRequest(
        name=name, launch_site_lat=0.0, launch_site_lon=0.0,
        candidate_launch_time=epoch, provided_trajectory=trajectory,
    ))
    sampling = sampling_summary(trajectory)
    in_orbit, decayed_excluded = exclude_decayed(catalog, epoch)
    max_alt = max(p.alt_km for p in timeline.points)
    band = prefilter_catalog_by_altitude(in_orbit, max_trajectory_alt_km=max_alt, buffer_km=100.0)
    freshness = {
        "ingestion_state": ingestion.get("state"),
        "ingestion_label": ingestion.get("label") or STATE_LABELS.get(ingestion.get("state"), "Ingestion status unknown"),
        "ingestion_reasons": list(ingestion.get("reasons") or []),
        "last_success_at": ingestion.get("last_success_at"),
        "catalogue_objects": len(catalog),
        "decayed_before_epoch_excluded": decayed_excluded,
        "no_element_set_not_screened": no_elements,
        "fetched_groups": list(feeds.get("groups") or []),
        **element_age_summary(band, epoch),
    }
    result: dict = {
        "label": SCREENING_LABEL,
        "launch_time_utc": epoch.isoformat().replace("+00:00", "Z"),
        "launch_time_locked": True,
        "launch_time_lock_reason": LAUNCH_TIME_LOCK_REASON,
        "reference_frame": trajectory.reference_frame,
        "sampling": sampling,
        "freshness": freshness,
        "screening_radius_km_min": radius_model.floor_km,
        "radius_model": radius_model.label,
        "radius_model_name": radius_model.name,
        "max_element_age_days": max_age_days,
        "max_trajectory_altitude_km": round(max_alt, 1),
        "encounters": [],
        "encounters_total": 0,
        "low_confidence_encounters": [],
        "low_confidence_total": 0,
        "unresolved_banner": None,
        "unresolved": [],
        "unresolved_total": 0,
        "warnings": [w for w in timeline.data_quality_warnings if not w.startswith(_SWEEP_NOTE_PREFIX)],
        "screened_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "not_screened_note": no_elements_sentence(no_elements),
        **honesty_fields(trajectory.synthetic),      # 18 SDS warning always; SYNTHETIC banner when flagged
        "track": _chart_track(trajectory, epoch),
    }

    # 1. Freshness gate: a stale catalogue never produces a verdict other than CANNOT_SCREEN.
    if ingestion.get("state") == "STALE":
        result.update(
            outcome="CANNOT_SCREEN",
            statement="Cannot screen: the catalogue ingestion is stale, so the available element sets do not "
                      "support a screening verdict.",
            reasons=freshness["ingestion_reasons"] or ["Ingestion status is STALE."],
        )
    return {"result": result, "timeline": timeline, "in_orbit": in_orbit, "band": band, "epoch": epoch,
            "feeds": feeds, "freshness": freshness, "sampling": sampling, "radius_model": radius_model,
            "max_age_days": max_age_days}


def finish_screen(ctx: dict, report) -> dict:
    """Verdict from a conjunction report, in the approved order. Shared with the Plan V2 sweep engine."""
    result, band, epoch, feeds = ctx["result"], ctx["band"], ctx["epoch"], ctx["feeds"]
    freshness, sampling = ctx["freshness"], ctx["sampling"]
    unresolved = unresolved_objects(report, band, epoch, feeds, ctx["max_age_days"], ctx["radius_model"])
    unresolved_ids = {u["norad_id"] for u in unresolved}
    resolved_matches = [m for m in report.matches if m.norad_id not in unresolved_ids]
    stale_matches = [m for m in report.matches if m.norad_id in unresolved_ids]
    freshness["stale_over_14d"] = len(report.stale_norads)   # same reference time as the verdict
    result.update(
        objects_screened=report.total_objects_scanned,
        encounters_total=len(resolved_matches),
        encounters=[m.model_dump() for m in resolved_matches[:ENCOUNTER_LIST_CAP]],
        low_confidence_total=len(stale_matches),
        low_confidence_encounters=[m.model_dump() for m in stale_matches[:ENCOUNTER_LIST_CAP]],
        unresolved_total=len(unresolved),
        unresolved=unresolved[:UNRESOLVED_LIST_CAP],
        unresolved_banner=cannot_be_clear_banner(unresolved, ctx["max_age_days"]),
        unresolved_by_category=category_counts(unresolved),
    )
    # Notes keep context that is not already stated by the banner / unresolved list.
    covered = ("freshness boundary", "did not propagate", "epochs are later", "could not be parsed")
    result["warnings"] = list(dict.fromkeys(
        [*result["warnings"], *(w for w in report.data_quality_warnings if not any(c in w for c in covered))]))

    resolved_count = report.total_objects_scanned - len(unresolved)
    # 3. Verdict, in the approved order.
    if resolved_matches:
        m = resolved_matches[0]
        who = m.entity_name or f"NORAD {m.norad_id}"
        result.update(outcome="CLOSE_APPROACH",
                      statement=(f"Closest sampled approach {m.miss_distance_km:.2f} km to {who} (NORAD {m.norad_id}) "
                                 f"at t+{m.t_sec:g} s, inside the screening radius "
                                 f"({ctx['radius_model'].name}: ≥ {result['screening_radius_km_min']:.0f} km, wider by object class, orbit regime "
                                 f"and element-set age). "
                                 f"{len(resolved_matches)} object(s) with element sets ≤ {ctx['max_age_days']:g} days old inside the radius."),
                      reasons=[])
    elif unresolved:
        result.update(outcome="CANNOT_SCREEN",
                      statement=(f"Screened {report.total_objects_scanned:,} in-band objects. No approach inside the "
                                 f"screening radius by the {resolved_count:,} objects with element sets ≤ {ctx['max_age_days']:g} days old, "
                                 f"but {len(unresolved):,} object(s) are unresolved, so the result cannot be CLEAR."),
                      reasons=[])
    elif not report.screenable:
        result.update(outcome="CANNOT_SCREEN",
                      statement="Cannot screen: the available catalogue does not support a verdict for this trajectory.",
                      reasons=list(report.data_quality_warnings) or ["The catalogue could not be screened."])
    else:
        result.update(outcome="CLEAR",
                      statement=(f"{CLEAR_STATEMENT} (supplied states at most {sampling['max_gap_s']:g} s apart; "
                                 f"screening radius ≥ {result['screening_radius_km_min']:.0f} km)."),
                      reasons=[])
    return result
