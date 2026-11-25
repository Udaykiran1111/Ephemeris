"""Offline evaluation of the assistant's found / not-found decision (Step 13, job 2).

Runs every question in tests/data/assistant_eval.json through the OFFLINE resolver only
(`backend.assistant._ask_mock`): no language-model provider is ever called, whatever keys are configured.
Database access is inside a read-only transaction; the embedding model loads from the local cache
(HF_HUB_OFFLINE=1).

    python -m backend.assistant_eval [--label before] [--out logs/assistant_eval_before.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")

ROOT = Path(__file__).resolve().parents[1]
EVAL_FILE = ROOT / "tests" / "data" / "assistant_eval.json"


def load_eval(path: Path = EVAL_FILE) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["questions"]


def source_matches(expected: list[str], got: list[str]) -> bool:
    for e in expected:
        if e.endswith("*"):
            if any(g.startswith(e[:-1]) for g in got):
                return True
        elif e in got:
            return True
    return False


def score(items: list[dict], results: dict[str, dict]) -> dict:
    """Precision / recall of FOUND, where a FOUND answer citing none of the expected sources is a false
    positive (it presented the wrong record as the answer). Pure; unit-tested."""
    tp = fp = fn = tn = 0
    wrong = []
    for it in items:
        r = results[it["id"]]
        found = bool(r.get("grounded"))
        if it["expect"] == "found":
            if found and source_matches(it["expect_sources_any"], r.get("sources", [])):
                tp += 1
            elif found:
                fp += 1
                fn += 1
                wrong.append({**it, "outcome": "found, wrong source", "sources": r.get("sources", [])})
            else:
                fn += 1
                wrong.append({**it, "outcome": "not found (expected found)", "sources": []})
        else:
            if found:
                fp += 1
                wrong.append({**it, "outcome": "found (expected not found)", "sources": r.get("sources", [])})
            else:
                tn += 1
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(precision, 3), "recall": round(recall, 3),
            "correct": len(items) - len(wrong), "total": len(items), "wrong": wrong}


async def run(conn: Any, items: list[dict]) -> dict[str, dict]:
    from backend.assistant import _ask_mock
    out = {}
    for it in items:
        res = await _ask_mock(conn, it["q"])
        out[it["id"]] = {"grounded": res.get("grounded"), "sources": res.get("sources", []),
                         "answer": res.get("answer", ""), "queries": res.get("queries_run", []),
                         "distances": [round(h.get("distance"), 3) for h in res.get("incidents_retrieved", [])
                                       if isinstance(h, dict) and h.get("distance") is not None]}
    return out


async def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="run")
    ap.add_argument("--out")
    ap.add_argument("--set", default=str(EVAL_FILE))
    args = ap.parse_args(argv)
    import asyncpg
    dsn = os.environ.get("DATABASE_URL", "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg", "postgresql"), ssl=False)
    items = load_eval(args.set)
    try:
        async with conn.transaction(readonly=True):
            results = await run(conn, items)
    finally:
        await conn.close()
    s = score(items, results)
    print(f"[{args.label}] correct {s['correct']}/{s['total']}  precision {s['precision']}  recall {s['recall']}  "
          f"(TP {s['tp']}, FP {s['fp']}, FN {s['fn']}, TN {s['tn']})")
    for it in items:
        r = results[it["id"]]
        flag = "  " if not any(w["id"] == it["id"] for w in s["wrong"]) else "XX"
        print(f" {flag} {it['id']} expect={it['expect']:9} got={'found' if r['grounded'] else 'not_found':9} "
              f"src={r['sources'][:3]} d={r['distances']}  | {it['q']}")
    if args.out:
        Path(args.out).write_text(json.dumps({"label": args.label, "score": s, "results": results}, indent=2, default=str),
                                  encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
