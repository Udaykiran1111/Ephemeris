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




# ─── Real LLM path (Step 14; owner-approved, capped) ─────────────────────────────
class CallBudget:
    """Counts model requests and refuses the one that would exceed the cap."""

    def __init__(self, cap: int) -> None:
        self.cap, self.used = cap, 0

    def take(self) -> None:
        if self.used >= self.cap:
            raise RuntimeError(f"LLM call budget of {self.cap} reached")
        self.used += 1


def interleave(*lists: list[dict]) -> list[dict]:
    out, i = [], 0
    while any(i < len(x) for x in lists):
        out += [x[i] for x in lists if i < len(x)]
        i += 1
    return out


async def run_llm(conn: Any, items: list[dict], cap: int) -> tuple[dict[str, dict], CallBudget]:
    """Configured provider's tool loop called directly (no silent fallback to the offline resolver)."""
    from google import genai
    from backend.assistant import _ask_gemini
    from backend.config import load_settings
    settings = load_settings()
    if settings.llm_provider != "gemini" or not settings.gemini_api_key:
        raise SystemExit("this harness drives the configured Gemini path only")
    budget = CallBudget(cap)
    real_client = genai.Client

    def counting_client(*a, **kw):
        client = real_client(*a, **kw)
        original = client.models.generate_content

        def generate_content(*ga, **gkw):
            budget.take()
            return original(*ga, **gkw)
        client.models.generate_content = generate_content
        return client

    out: dict[str, dict] = {}
    genai.Client = counting_client
    try:
        for it in items:
            if budget.used >= budget.cap - 1:      # a question needs at least two requests
                break
            before = budget.used
            try:
                res = await _ask_gemini(conn, it["q"], settings.gemini_api_key)
                out[it["id"]] = {"grounded": res.get("grounded"), "sources": res.get("sources", []),
                                 "answer": res.get("answer", ""), "calls": budget.used - before}
            except Exception as exc:
                out[it["id"]] = {"grounded": None, "sources": [], "answer": "", "calls": budget.used - before,
                                 "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
                # Stop at the cap, and at the first rate-limit/quota refusal: further requests would only
                # spend the budget on refusals (Step 14 run: 24 of 39 requests were 429s).
                if "budget" in str(exc) or "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                    break
    finally:
        genai.Client = real_client
    return out, budget


async def main_llm(cap: int = 40, out_path: str | None = None) -> None:
    import asyncpg
    dsn = os.environ.get("DATABASE_URL", "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    main_items, hold = load_eval(), load_eval(EVAL_FILE.with_name("assistant_eval_holdout.json"))
    items = interleave(main_items, hold)
    conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg", "postgresql"), ssl=False)
    try:
        async with conn.transaction(readonly=True):
            llm, budget = await run_llm(conn, items, cap)
            offline = await run(conn, [i for i in items if i["id"] in llm])
    finally:
        await conn.close()
    done = [i for i in items if i["id"] in llm and "error" not in llm[i["id"]]]
    s_llm, s_off = score(done, llm), score(done, offline)
    print(f"LLM requests used: {budget.used}/{cap}; questions run: {len(llm)} of {len(items)}; "
          f"errors: {sum(1 for v in llm.values() if 'error' in v)}")
    print(f"LLM     correct {s_llm['correct']}/{s_llm['total']} precision {s_llm['precision']} recall {s_llm['recall']}")
    print(f"offline correct {s_off['correct']}/{s_off['total']} precision {s_off['precision']} recall {s_off['recall']}")
    for it in items:
        if it["id"] not in llm:
            continue
        a, b = llm[it["id"]], offline[it["id"]]
        same = bool(a["grounded"]) == bool(b["grounded"]) and set(a["sources"]) == set(b["sources"])
        print(f" {'  ' if same else '<>'} {it['id']} expect={it['expect']:9} llm={a.get('error') or ('found' if a['grounded'] else 'not_found')} "
              f"{a['sources'][:3]} ({a['calls']} calls) | offline={'found' if b['grounded'] else 'not_found'} {b['sources'][:3]} | {it['q']}")
    if out_path:
        Path(out_path).write_text(json.dumps({"budget_used": budget.used, "cap": cap, "llm": llm, "offline": offline,
                                              "score_llm": s_llm, "score_offline": s_off}, indent=2, default=str),
                                  encoding="utf-8")


if __name__ == "__main__":
    import sys as _sys
    if "--llm" in _sys.argv:
        _i = _sys.argv.index("--llm")
        _out = _sys.argv[_sys.argv.index("--out") + 1] if "--out" in _sys.argv else None
        asyncio.run(main_llm(40, _out))
    else:
        asyncio.run(main())
