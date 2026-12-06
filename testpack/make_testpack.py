"""
Build the Ephemeris test pack (testpack/*): ready-to-paste Plan inputs, all SYNTHETIC, no real vehicle.

    venv\\Scripts\\python.exe -m testpack.make_testpack                  # files dated tomorrow (UTC)
    venv\\Scripts\\python.exe -m testpack.make_testpack --date 2026-12-07
    venv\\Scripts\\python.exe -m testpack.make_testpack --check          # validate the files on disk, write nothing

Offline only: no network, no database. Every file is checked against the real validators
(backend.plan.trajectory_v2.validate_v2, backend.plan.oem.parse_oem, backend.plan.models.ProvidedTrajectory,
backend.plan.screen_v2.check_window) and the first error of each bad file is printed, so testpack/README.md can
quote it.

Why a date: a V1 or OEM file is screened at its own epoch, and a V2 sweep must end within 7 days of the newest
catalogue fetch. Regenerate on the day you test so the epochs sit just ahead of the catalogue.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
R_EARTH = 6378.137
MU = 398600.4418


# ─── Builders ─────────────────────────────────────────────────────────────────

def teme_arc(epoch: datetime, alt_km: float = 550.0, inc_deg: float = 53.0, duration_s: int = 300,
             step_s: int = 5) -> list[dict]:
    """SYNTHETIC circular two-body arc in TEME (same shape as the Plan tab's 'Insert example' button)."""
    r = R_EARTH + alt_km
    v = math.sqrt(MU / r)
    n = v / r
    inc = math.radians(inc_deg)
    pts = []
    for t in range(0, duration_s + 1, step_s):
        u = n * t
        pts.append({
            "t_sec": float(t),
            "pos_eci_km": [round(r * math.cos(u), 3), round(r * math.sin(u) * math.cos(inc), 3),
                           round(r * math.sin(u) * math.sin(inc), 3)],
            "vel_eci_kms": [round(-v * math.sin(u), 6), round(v * math.cos(u) * math.cos(inc), 6),
                            round(v * math.cos(u) * math.sin(inc), 6)],
        })
    return pts


def v1_doc(epoch: datetime, **over) -> dict:
    doc = {
        "reference_frame": "TEME",
        "reference_epoch_utc": iso(epoch),
        "time_convention": "seconds_since_reference_epoch",
        "position_units": "km",
        "velocity_units": "km/s",
        "synthetic": True,                        # every test-pack trajectory is flagged (V1 optional field)
        "points": teme_arc(epoch),
    }
    doc.update(over)
    return doc


def oem_text(epoch: datetime, *, frame: str = "TEME", time_system: str = "UTC", segments: int = 1,
             swap_states: bool = False) -> str:
    pts = teme_arc(epoch)
    rows = [(epoch + timedelta(seconds=p["t_sec"]), p["pos_eci_km"], p["vel_eci_kms"]) for p in pts]
    if swap_states:                                  # states 10 and 11 out of order: time goes backwards
        rows[10], rows[11] = rows[11], rows[10]

    def fmt_t(t: datetime) -> str:
        return t.strftime("%Y-%m-%dT%H:%M:%S.000")

    def block(chunk) -> list[str]:
        start, stop = min(r[0] for r in chunk), max(r[0] for r in chunk)
        out = ["META_START",
               "OBJECT_NAME          = SYNTHETIC-TEST-ARC",
               "OBJECT_ID            = SYNTHETIC-0001",
               "CENTER_NAME          = EARTH",
               f"REF_FRAME            = {frame}",
               f"TIME_SYSTEM          = {time_system}",
               f"START_TIME           = {fmt_t(start)}",
               f"STOP_TIME            = {fmt_t(stop)}",
               "META_STOP",
               "COMMENT SYNTHETIC two-body arc, 550 km, 53 deg. Not a real vehicle."]   # recognised flag
        for t, r, v in chunk:
            out.append(f"{fmt_t(t)} {r[0]:.3f} {r[1]:.3f} {r[2]:.3f} {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
        return out

    lines = ["CCSDS_OEM_VERS = 2.0",
             f"CREATION_DATE  = {fmt_t(epoch - timedelta(hours=1))}",
             "ORIGINATOR     = EPHEMERIS-TESTPACK",
             ""]
    if segments == 1:
        lines += block(rows)
    else:
        half = len(rows) // 2
        lines += block(rows[:half]) + [""] + block(rows[half:])
    return "\n".join(lines) + "\n"


def v2_doc(window_start: datetime, *, alt_km: float, window_hours: float = 2.0) -> dict:
    from tests.fixtures.synthetic_ascent import synthetic_ascent
    doc = synthetic_ascent(target_alt_km=alt_km, duration_s=900.0, step_s=5.0, window_start=window_start,
                           window_hours=window_hours)
    doc["source"]["generated_at"] = iso(window_start - timedelta(days=1))
    for p in doc["points"]:                         # shorter numbers, easier to paste; still well inside limits
        p["pos_ecef_km"] = [round(c, 6) for c in p["pos_ecef_km"]]
        p["vel_ecef_kms"] = [round(c, 9) for c in p["vel_ecef_kms"]]
    return doc


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(day: date) -> dict[str, str]:
    t0 = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    files: dict[str, object] = {}

    # Plan V2 (sliding window)
    files["v2/v2_valid_550km_2h.json"] = v2_doc(t0, alt_km=550.0)
    files["v2/v2_valid_3000km_2h.json"] = v2_doc(t0, alt_km=3000.0)
    files["v2/v2_bad_window_8h.json"] = v2_doc(t0, alt_km=550.0, window_hours=8.0)
    files["v2/v2_bad_liftoff_10d_ahead.json"] = v2_doc(t0 + timedelta(days=10), alt_km=550.0)
    no_site = v2_doc(t0, alt_km=550.0)
    del no_site["launch_site"]
    files["v2/v2_bad_missing_launch_site.json"] = no_site
    bad_time = v2_doc(t0, alt_km=550.0)
    bad_time["points"][10]["t_sec"] = bad_time["points"][9]["t_sec"]
    files["v2/v2_bad_time_not_increasing.json"] = bad_time

    # Plan V1 (locked time, TEME JSON): epoch = 00:00 UTC on the chosen day
    files["v1/v1_valid_550km.json"] = v1_doc(t0)
    files["v1/v1_bad_frame_gcrf.json"] = v1_doc(t0, reference_frame="GCRF")
    files["v1/v1_bad_units_m.json"] = v1_doc(t0, position_units="m", velocity_units="m/s")
    # 2,001 states (10,000 s at 5 s): one over the screen limit (backend/plan/screen_limits.py, 2,000)
    files["v1/v1_bad_2001_points.json"] = v1_doc(t0, points=teme_arc(t0, duration_s=10000, step_s=5))

    # OEM (KVN)
    files["oem/oem_valid_teme_utc.oem"] = oem_text(t0)
    files["oem/oem_bad_frame_eme2000.oem"] = oem_text(t0, frame="EME2000")
    files["oem/oem_bad_time_system_tai.oem"] = oem_text(t0, time_system="TAI")
    files["oem/oem_bad_two_segments.oem"] = oem_text(t0, segments=2)
    files["oem/oem_bad_time_not_increasing.oem"] = oem_text(t0, swap_states=True)

    return {k: (v if isinstance(v, str) else json.dumps(v, indent=1) + "\n") for k, v in files.items()}


# ─── Self-check against the real validators ─────────────────────────────────────

def check(files: dict[str, str]) -> list[tuple[str, bool, str]]:
    from pydantic import ValidationError

    from backend.plan.models import ProvidedTrajectory
    from backend.plan.oem import parse_oem
    from backend.plan.screen_v2 import V2ScreenRefused, check_window
    from backend.plan.trajectory_v2 import validate_v2

    out = []
    for name, text in sorted(files.items()):
        raw = text.encode()
        if name.startswith("v2/"):
            res = validate_v2(raw)
            first = res.errors[0] if res.errors else ""
            if res.ok:
                win = res.trajectory.valid_liftoff_window_utc
                start = win.start
                end = win.end if "window_8h" in name else min(win.end, start + timedelta(hours=2))
                # The 7-day lead check needs the newest fetch time; use "now" as a stand-in (offline).
                try:
                    check_window(res.trajectory, start, end, {"last_success_at": datetime.now(timezone.utc)})
                    sweep = "sweep window accepted"
                except V2ScreenRefused as exc:
                    sweep = f"sweep refused: {exc}"
                first = (" | ".join(res.notes) + " | " if res.notes else "") + sweep
            out.append((name, res.ok, first))
        elif name.startswith("oem/"):
            res = parse_oem(raw)
            from backend.plan.oem import is_synthetic_comment
            if not any(is_synthetic_comment(line.strip()) for line in text.splitlines()):
                out.append((name, False, "NOT FLAGGED SYNTHETIC"))
                continue
            out.append((name, res.ok, res.errors[0] if res.errors else f"notes: {res.notes}"))
        else:
            if json.loads(text).get("synthetic") is not True:
                out.append((name, False, "NOT FLAGGED SYNTHETIC"))
                continue
            try:
                traj = ProvidedTrajectory.model_validate_json(raw)
                from backend.plan.screen_limits import point_limit_error
                too_many = point_limit_error(len(traj.points))
                out.append((name, too_many is None, too_many or "valid (synthetic)"))
            except ValidationError as exc:
                e = exc.errors()[0]
                out.append((name, False, f"{'.'.join(map(str, e['loc']))}: {e['msg']}"))
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", help="UTC day for epochs and liftoff windows (YYYY-MM-DD); default tomorrow")
    ap.add_argument("--check", action="store_true", help="validate the files on disk and write nothing")
    args = ap.parse_args(argv)

    if args.check:
        files = {str(p.relative_to(HERE)).replace("\\", "/"): p.read_text(encoding="utf-8")
                 for sub in ("v1", "v2", "oem") for p in sorted((HERE / sub).glob("*")) if p.is_file()}
    else:
        day = date.fromisoformat(args.date) if args.date else (datetime.now(timezone.utc) + timedelta(days=1)).date()
        files = build(day)
        for name, text in files.items():
            path = HERE / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {len(files)} files for {day.isoformat()} (00:00 UTC epochs; V2 window 00:00-02:00 UTC)")
    bad_expectation = 0
    for name, ok, msg in check(files):
        expect_ok = "_valid_" in name or name.endswith(("window_8h.json", "10d_ahead.json"))
        flag = "" if ok == expect_ok else "   <-- UNEXPECTED"
        bad_expectation += bool(flag)
        print(f"{'VALID  ' if ok else 'INVALID'} {name}: {msg}{flag}")
    return 1 if bad_expectation else 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))
    sys.exit(main(sys.argv[1:]))
