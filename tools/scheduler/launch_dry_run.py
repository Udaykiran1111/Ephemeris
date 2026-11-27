"""Step 17 dry run of the CelesTrak per-launch jobs: NO network, NO database writes.

    venv\\Scripts\\python.exe -m tools.scheduler.launch_dry_run [--out logs/step17_launch_dry_run.json]

* Reads the live scheduler state and ledger in a READ ONLY session (default_transaction_read_only = on):
  the last attempt per feed, the kill switches and the halt flag, and, for the 15 launches, how many of
  the Step 13 "outside our feeds" objects (logs/breakdown_before_satcat.json, 14,854 ids) each holds and
  how many already have a shared element set.
* Simulates the Task Scheduler ticks (every 30 min at :00 and :30) with the real plan_tick(), launches
  switched on. Every simulated launch fetch goes through the real pipeline.celestrak_omm.fetch_group()
  into an httpx.MockTransport that records the URL, scheme and User-Agent and answers 200 "[]". Other
  feeds are only marked as attempted (their own schedule is unchanged and not part of this dry run).
* Two failure scenarios on copies of the same state: HTTP 429 on the third launch (halt) and a network
  error on the first launch (all launches pause for 2 h).
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

IDS_FILE = Path("logs/breakdown_before_satcat.json")
BUCKET = "no_elements:outside_ingested_feeds"
TICK = timedelta(minutes=30)


async def read_live() -> dict:
    import asyncpg

    from backend.config import load_settings
    from pipeline import scheduler as sch
    ids = json.loads(IDS_FILE.read_text(encoding="utf-8"))["members"][BUCKET]
    conn = await asyncpg.connect(load_settings().database_url, timeout=20,
                                 server_settings={"default_transaction_read_only": "on"})
    try:
        ro = await conn.fetchval("SHOW transaction_read_only")
        state = await sch.read_state(conn)
        attempts = await sch.last_attempts(conn)
        rows = await conn.fetch(
            """SELECT left(s.intl_designator, 8) AS launch, count(*) AS outside,
                      count(*) FILTER (WHERE EXISTS (SELECT 1 FROM tle_history_shared t WHERE t.entity_id = e.id))
                        AS with_elements,
                      min(e.name) AS example
               FROM entities e JOIN satcat_staging s ON s.norad_id = e.norad_id
               WHERE e.norad_id = ANY($1::int[]) AND left(s.intl_designator, 8) = ANY($2::text[])
               GROUP BY 1""", ids, list(sch.LAUNCH_ORDER))
    finally:
        await conn.close()
    per = {r["launch"]: dict(r) for r in rows}
    return {"read_only": ro, "state": state, "attempts": attempts, "ids_total": len(ids),
            "launches": [{"n": i + 1, "intdes": d, **{k: per.get(d, {}).get(k) for k in
                                                       ("outside", "with_elements", "example")}}
                         for i, d in enumerate(sch.LAUNCH_ORDER)]}


def mock_client(log: list, answer):
    import httpx

    from pipeline import celestrak_omm

    def handler(request: httpx.Request) -> httpx.Response:
        log.append({"url": str(request.url), "scheme": request.url.scheme,
                    "user_agent": request.headers.get("User-Agent")})
        assert request.headers.get("User-Agent") == celestrak_omm.USER_AGENT
        return answer(request)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def simulate(start: datetime, attempts: dict, *, answer, hours: float, stop_after_launches: int = 15,
                   state: dict | None = None) -> dict:
    from pipeline import celestrak_omm
    from pipeline import scheduler as sch
    last = {k: (dict(v) if isinstance(v, dict) else v) for k, v in attempts.items()}
    row = {"enabled": True, "halted_at": None, "halted_reason": None}
    t, ticks, calls, launches = start, [], [], 0
    async with mock_client(calls, answer) as client:
        while t < start + timedelta(hours=hours) and launches < stop_after_launches:
            d = sch.plan_tick(t, last, env_on=True, db_row=row, launches_on=True)
            entry = {"tick_utc": t.isoformat(), "action": d["action"], "job": d.get("job"), "reason": d["reason"]}
            if d["action"] == "run" and d["kind"] == "launch":
                launches += 1
                res = await celestrak_omm.fetch_group(client, d["job"])
                entry.update(url=res.url, fetch_status=res.status, http_status=res.http_status)
                ok = res.http_status == 200
                last[d["job"]] = {"at": t, "ok": ok, "fetch_status": res.status}
                if res.http_status in sch.HALTING_HTTP:
                    row.update(halted_at=t, halted_reason=f"HTTP {res.http_status} on '{d['job']}'")
                    entry["halted"] = True
            elif d["action"] == "run":
                last[d["job"]] = {"at": t, "ok": True}       # other feeds: schedule only, no mocked request
            if d["action"] != "idle" or entry["reason"] != "nothing due":
                ticks.append(entry)
            if d["action"] == "halted":
                break
            t += TICK
    return {"ticks": ticks, "requests": calls}


def next_tick(now: datetime) -> datetime:
    t = now.replace(second=0, microsecond=0)
    return t + timedelta(minutes=(30 - t.minute % 30))


def main(argv=None) -> int:
    import httpx
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    live = asyncio.run(read_live())
    start = next_tick(datetime.now(timezone.utc))
    ok = lambda r: httpx.Response(200, text="[]")  # noqa: E731
    normal = asyncio.run(simulate(start, live["attempts"], answer=ok, hours=24))

    def third_429(r, n=[0]):
        n[0] += 1
        return httpx.Response(429, text="Too Many Requests") if n[0] == 3 else httpx.Response(200, text="[]")
    halt = asyncio.run(simulate(start, live["attempts"], answer=third_429, hours=24))

    def first_net(r, n=[0]):
        n[0] += 1
        if n[0] == 1:
            raise httpx.ConnectError("simulated hotspot drop", request=r)
        return httpx.Response(200, text="[]")
    net = asyncio.run(simulate(start, live["attempts"], answer=first_net, hours=6, stop_after_launches=3))

    out = {"generated_utc": datetime.now(timezone.utc).isoformat(), "network": "none (httpx.MockTransport)",
           "database": f"read only ({live['read_only']})", "live_state": live["state"],
           "ids_total": live["ids_total"], "launches": live["launches"],
           "schedule_from": start.isoformat(), "normal": normal, "scenario_429_on_third": halt,
           "scenario_network_error_on_first": net}
    if args.out:
        Path(args.out).write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    print(f"Database read only: {live['read_only']}. Network: none (mock transport).")
    print(f"\n15 launches ({live['ids_total']:,} 'outside our feeds' ids; counts read now):")
    print(f"{'#':>2}  {'INTDES':<9} {'outside':>7} {'with set now':>12}  example")
    for x in live["launches"]:
        print(f"{x['n']:>2}  {x['intdes']:<9} {x['outside'] or 0:>7} {x['with_elements'] or 0:>12}  {x['example']}")
    print(f"    total     {sum(x['outside'] or 0 for x in live['launches']):>7} "
          f"{sum(x['with_elements'] or 0 for x in live['launches']):>12}")
    print(f"\nSchedule if launches were switched on (ticks every 30 min from {start:%Y-%m-%d %H:%M} UTC):")
    for e in normal["ticks"]:
        extra = f"  -> {e['url']}  [{e['fetch_status']}]" if e.get("url") else ""
        print(f"  {e['tick_utc'][:16]}  {e['action']:<6} {e['job'] or '':<22}{extra}")
    print(f"  requests made to the mock: {len(normal['requests'])}; "
          f"User-Agent: {normal['requests'][0]['user_agent'] if normal['requests'] else '-'}; "
          f"schemes: {sorted({c['scheme'] for c in normal['requests']})}")
    print("\nScenario: HTTP 429 on the third launch")
    for e in halt["ticks"][-3:]:
        print(f"  {e['tick_utc'][:16]}  {e['action']:<6} {e['job'] or '':<22} {e.get('http_status') or ''} "
              f"{'HALTED' if e.get('halted') else ''} {e['reason'] if e['action'] == 'halted' else ''}")
    print(f"  requests after the 429: {len(halt['requests']) - 3}")
    print("\nScenario: network error on the first launch")
    for e in net["ticks"]:
        print(f"  {e['tick_utc'][:16]}  {e['action']:<6} {e['job'] or '':<22} {e.get('fetch_status') or ''}  "
              f"{e['reason'] if e['action'] == 'idle' else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
