"""Run real and derived OEM files through the real API path: validate -> upload -> screen (S5 phase 3).

    venv\\Scripts\\python.exe tools\\qa\\run_oem_matrix.py --base-url http://127.0.0.1:8020 [--only 16_past.oem]
        [--window-start 2026-12-08T00:00:00Z --window-end 2026-12-08T02:00:00Z] [--json out.json]

Point it ONLY at a local API on a scratch database: it stores the uploads and screen results there. With
AUTH_MODE=open the API's browser cookie is sent back on every request (as a browser would). Prints a markdown
table: file, expected (tools/qa/make_oem_variants.py EXPECTED for derived files), actual, PASS/FAIL.
Files: testpack/real_local/*.{txt,asc} and testpack/real_local/derived/* (both git-ignored).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
REAL = ROOT / "testpack/real_local"


def files(only: str | None) -> list[Path]:
    out = sorted(p for p in REAL.glob("*") if p.is_file() and p.suffix in (".txt", ".asc"))
    out += sorted((REAL / "derived").glob("*")) if (REAL / "derived").exists() else []
    return [p for p in out if not only or p.name == only]


def judge(expected: str, row: dict) -> bool:
    """'reject: a ... b' -> rejected and every fragment in the errors; 'accept[; ...]' -> validated, with any
    'note: x' in the notes and any 'screen VERDICT' as the outcome."""
    if expected.startswith("reject:"):
        frags = [f.strip() for f in expected[len("reject:"):].split("...")]
        alt = [f.strip() for f in frags[0].split(" / ")] if " / " in frags[0] else None
        text = " ".join(row["errors"])
        if row["ok"]:
            return False
        if alt:
            return all(any(x in text for x in (f"missing {a}", a)) for a in alt[1:]) and alt[0] in text
        return all(f in text for f in frags)
    ok = row["ok"]
    for part in expected.split(";")[1:]:
        part = part.strip()
        if part.startswith("note:"):
            ok &= any(part[5:].strip() in n for n in row["notes"])
        elif part.startswith("screen "):
            want = part.split()[1]
            if want in ("CLEAR", "CLOSE_APPROACH", "CANNOT_SCREEN"):
                ok &= row.get("outcome") == want
            else:
                ok &= row.get("outcome") is not None
        elif part.startswith("slice starts at USEABLE_START_TIME"):
            ok &= bool(row.get("slice")) and row["slice"]["start_utc"] == row.get("usable_start_utc")
        elif part.startswith("default slice"):
            ok &= bool(row.get("slice")) and row["slice"]["duration_s"] == 7200 and row["slice"]["default"]
    return bool(ok)


def run_one(c: httpx.Client, cookie: dict, path: Path, window: dict) -> dict:
    raw = path.read_bytes()
    row = {"file": path.name, "bytes": len(raw), "ok": False, "errors": [], "notes": []}
    t0 = time.time()
    params = {k: v for k, v in (("window_start", window.get("start")), ("window_end", window.get("end"))) if v}
    r = c.post("/plan/oem/validate", content=raw, params=params, headers={"Content-Type": "text/plain", **cookie})
    if r.status_code != 200:
        row["errors"] = [f"HTTP {r.status_code}: {r.text[:200]}"]
        row["seconds"] = round(time.time() - t0, 2)
        return row
    v = r.json()
    row.update(ok=v["ok"], errors=v["errors"], notes=v["notes"], metadata=v.get("metadata"))
    s = v.get("summary") or {}
    if s:
        row.update(slice=s.get("slice"), file_info=s.get("file"), usable_start_utc=(s.get("file") or {}).get("usable_start_utc"))
    if v["ok"]:
        u = c.post("/plan/trajectories", params={"format": "oem", **params}, content=raw,
                   headers={"Content-Type": "text/plain", **cookie})
        if u.status_code != 200:
            row["errors"].append(f"upload HTTP {u.status_code}: {u.text[:200]}")
        else:
            body = {"trajectory_sha256": u.json()["sha256"]}
            if window.get("start"):
                body["window_start_utc"] = window["start"]
            if window.get("end"):
                body["window_end_utc"] = window["end"]
            sc = c.post("/plan/screens", json=body, headers=cookie, timeout=300)
            if sc.status_code != 200:
                row["errors"].append(f"screen HTTP {sc.status_code}: {sc.text[:300]}")
            else:
                res = sc.json()["result"]
                row.update(outcome=res.get("outcome"), statement=res.get("statement"),
                           unresolved=res.get("unresolved_total"), encounters=res.get("encounters_total"),
                           unresolved_by_category=res.get("unresolved_by_category"),
                           banner=res.get("unresolved_banner"), self_exclusion=res.get("self_exclusion"),
                           top=[(m.get("entity_name"), m.get("norad_id"), m.get("miss_distance_km"))
                                for m in (res.get("encounters") or [])[:3]],
                           warnings=res.get("warnings"))
    row["seconds"] = round(time.time() - t0, 2)
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8020")
    ap.add_argument("--only")
    ap.add_argument("--window-start")
    ap.add_argument("--window-end")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    from tools.qa.make_oem_variants import EXPECTED
    c = httpx.Client(base_url=a.base_url, timeout=120)
    first = c.get("/health/status")
    sc = first.headers.get("set-cookie", "")
    cookie = {"cookie": "eph_bid=" + sc.split("eph_bid=")[1].split(";")[0]} if "eph_bid=" in sc else {}
    rows = []
    for p in files(a.only):
        row = run_one(c, cookie, p, {"start": a.window_start, "end": a.window_end})
        exp = EXPECTED.get(p.name)
        row["expected"] = exp
        row["pass"] = judge(exp, row) if exp else None
        rows.append(row)
        short = (row.get("outcome") or ("valid" if row["ok"] else "rejected: " + "; ".join(row["errors"])[:110]))
        print(f"| {p.name} | {exp or 'real file'} | {short} | {'' if exp is None else 'PASS' if row['pass'] else 'FAIL'} "
              f"| {row['seconds']} s |", flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    return 0 if all(r["pass"] is not False for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
