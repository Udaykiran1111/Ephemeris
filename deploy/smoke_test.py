"""Smoke test of the running production stack. One line per check.

    deploy/smoke_test.sh            (= python -m deploy.smoke_test): the laptop rehearsal (deploy/rehearse.sh up)
    deploy/smoke_test.sh --base-url https://ephemeris.example.org [options]: any running deployment, over HTTP only

REMOTE MODE (--base-url; see remote_main and deploy/rehearsal.md "Smoke test against any URL"):
* default: read-only checks only. Health and status line, 401s without a token, docs disabled, CORS, the edge
  headers (skip with --no-edge when talking to the API directly), a route budget and the per-IP limit (skip with
  --skip-limits; they block your IP for up to a minute). Read-only means no request that can write: no login,
  no sweep; refused requests (401, 404, 429) write nothing.
* --allow-writes --user NAME (password from SMOKE_PASSWORD or a prompt): the SAFE write checks, which add only
  audit rows, failed-login counts and one saved sweep for that user: "alice" cannot log in, analyst login,
  8 h sweep refused, one 2 h sweep accepted and finished, a second one refused, the per-user limit.
* --lockout (with --allow-writes): 5 wrong passwords lock that account for LOGIN_LOCKOUT_MINUTES (15).
What remote mode cannot check (run these on the VM itself, DEPLOY_ORACLE / RUNBOOK): deploy.check, rows added at
startup, scheduler and monitors silent, backup and restore drill.

REHEARSAL MODE (no --base-url):

Talks to https://localhost:8443 through Caddy (TLS verified against Caddy's local CA), and to the containers with
`docker compose -p ephemeris-rehearsal`. Writes only to the rehearsal database. No external network calls: the
scheduler probe runs on the internal network against a recording mock proxy.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "deploy" / ".rehearsal"
BASE = "https://localhost:8443"
PROJECT = "ephemeris-rehearsal"
DC = ["docker", "compose", "-p", PROJECT, "-f", str(ROOT / "deploy/docker-compose.prod.yml"),
      "-f", str(ROOT / "deploy/docker-compose.rehearsal.yml"),
      "--env-file", str(ROOT / "deploy/.env.production")]
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""), flush=True)
    return bool(ok)


def sh(args: list[str], stdin: str | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout, env=ENV,
                          encoding="utf-8", errors="replace")


def psql(sql: str) -> str:
    return sh(DC + ["exec", "-T", "db", "psql", "-U", "ephemeris", "-d", "ephemeris", "-Atc", sql]).stdout.strip()


def env_value(name: str) -> str:
    for line in (ROOT / "deploy/.env.production").read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1]
    return ""


def main() -> int:
    if not (ROOT / "deploy/.env.production").read_text(encoding="utf-8").startswith("# REHEARSAL"):
        print("deploy/.env.production is not the rehearsal file; run deploy/rehearse.sh up first")
        return 2
    sh(DC + ["cp", "web:/data/caddy/pki/authorities/local/root.crt", str(R / "caddy-root.crt")])
    c = httpx.Client(base_url=BASE, verify=str(R / "caddy-root.crt"), timeout=30)
    password = (R / "smoke.pw").read_text(encoding="utf-8").strip()
    manifest = json.loads((R / "manifest.json").read_text(encoding="utf-8"))["counts"]

    # 1. health
    r = c.get("/api/health")
    check("health OK (TLS via Caddy's local CA)", r.status_code == 200 and r.json() == {"status": "ok", "db": "ok"}, r.text[:80])
    r = c.get("/api/health/status")
    check("status line", r.status_code == 200 and r.text.startswith("ephemeris ") and "scheduler off" in r.text
          and "monitors off" in r.text, r.text.strip())

    # 2. protected routes without a token
    for method, path in (("GET", "/api/cases"), ("GET", "/api/plan/v2/saved-sweeps"),
                         ("POST", "/api/assistant/ask"), ("GET", "/api/entities/stats/system_logs"),
                         ("POST", "/api/alerts/1/acknowledge")):
        r = c.request(method, path, json={})
        check(f"401 without token: {method} {path}", r.status_code == 401, str(r.status_code))

    # 3. demo accounts
    users = psql("SELECT string_agg(username, ',' ORDER BY username) FROM users")
    check("no alice / demo accounts (users = smoke only)", users == "smoke", users)
    r = c.post("/api/auth/login", json={"username": "alice", "password": "alice123"})
    check("alice cannot log in", r.status_code == 401, str(r.status_code))

    # 4. no seed rows added by startup
    for table in ("entities", "tle_history", "alerts", "satcat_staging", "ingestion_runs"):
        n = int(psql(f"SELECT count(*) FROM {table}") or -1)
        check(f"no rows added at startup: {table}", n == manifest[table], f"{n} vs seed {manifest[table]}")
    check("no cases created at startup", psql("SELECT count(*) FROM cases") == "0")

    # 5. headers, CORS, docs
    r = c.get("/")
    h = r.headers
    csp = h.get("content-security-policy", "")
    check("security headers (HSTS, CSP frame-ancestors 'none', nosniff, DENY, referrer)",
          "max-age=31536000" in h.get("strict-transport-security", "") and "frame-ancestors 'none'" in csp
          and h.get("x-content-type-options") == "nosniff" and h.get("x-frame-options") == "DENY"
          and h.get("referrer-policy") == "strict-origin-when-cross-origin" and "server" not in h,
          f"server={h.get('server')}")
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    ok_o = c.options("/api/auth/login", headers={"Origin": "https://localhost", **pre})
    bad_o = c.options("/api/auth/login", headers={"Origin": "https://evil.example", **pre})
    check("CORS: own origin allowed, other origin not",
          ok_o.headers.get("access-control-allow-origin") == "https://localhost"
          and "access-control-allow-origin" not in bad_o.headers,
          f"own={ok_o.headers.get('access-control-allow-origin')} other={bad_o.headers.get('access-control-allow-origin')}")
    for path in ("/api/docs", "/api/redoc", "/api/openapi.json"):
        r = c.get(path)
        check(f"docs disabled: {path}", r.status_code == 404, str(r.status_code))

    # 6. deployment check inside the api container
    p = sh(DC + ["exec", "-T", "api", "python", "-m", "deploy.check"])
    check("deploy.check (environment, public deployment check, DB checks, migrations)", p.returncode == 0,
          " | ".join(x.strip() for x in p.stdout.splitlines() if x.strip()))

    # 7. login + one V2 sweep within limits
    r = c.post("/api/auth/login", json={"username": "smoke", "password": password})
    token = r.json().get("access_token") if r.status_code == 200 else None
    check("analyst login", bool(token), str(r.status_code))
    auth = {"Authorization": f"Bearer {token}"}
    traj = json.loads((ROOT / "testpack/v2/v2_valid_550km_2h.json").read_text(encoding="utf-8"))
    w = traj["valid_liftoff_window_utc"]
    wide = {**traj, "valid_liftoff_window_utc": {**w, "end": w["start"].replace("T00:00:00", "T08:00:00")}}
    r = c.post("/api/plan/v2/sweeps", headers=auth, json={"name": "smoke", "trajectory": wide,
                                                          "window_start_utc": w["start"],
                                                          "window_end_utc": w["start"].replace("T00:00:00", "T08:00:00")})
    check("8 h window refused (public limit 4 h)", r.status_code == 422 and "4 h" in r.text, f"{r.status_code} {r.text[:120]}")
    r = c.post("/api/plan/v2/sweeps", headers=auth, json={"name": "smoke", "trajectory": traj,
                                                          "window_start_utc": w["start"], "window_end_utc": w["end"]})
    job = r.json().get("job_id") if r.status_code == 202 else None
    check("2 h sweep accepted", bool(job), f"{r.status_code} {r.text[:120]}")
    r2 = c.post("/api/plan/v2/sweeps", headers=auth, json={"name": "smoke2", "trajectory": traj,
                                                           "window_start_utc": w["start"], "window_end_utc": w["end"]})
    check("second sweep for the same user refused while one is active", r2.status_code in (409, 429), str(r2.status_code))
    status, t0 = None, time.time()
    while job and time.time() - t0 < 600:
        s = c.get(f"/api/plan/v2/sweeps/{job}", headers=auth).json()
        status = (s.get("status") or "").lower()
        if status not in ("queued", "running"):
            break
        time.sleep(3)
    check("sweep finished", status in ("done", "completed", "succeeded", "finished"),
          f"{status} in {time.time() - t0:.0f} s")

    # 8. login lockout (5 failures -> locked) and per-user / per-IP request limits
    codes = [c.post("/api/auth/login", json={"username": "smoke", "password": "wrong-password-x"}).status_code
             for _ in range(6)]
    locked = c.post("/api/auth/login", json={"username": "smoke", "password": password}).status_code
    check("lockout after 5 failures (even the right password is refused)", codes[:5] == [401] * 5 and codes[5] == 429
          and locked == 429, f"{codes} then {locked}")
    sh(DC + ["exec", "-T", "api", "python", "-m", "backend.accounts", "unlock", "smoke"])
    user_limit = int(env_value("RATE_LIMIT_USER_PER_MIN") or 300)
    got = [c.get("/api/cases", headers=auth).status_code for _ in range(user_limit + 5)]
    check(f"per-user limit ({user_limit}/min) -> 429", 429 in got and got.index(429) <= user_limit + 1,
          f"first 429 at request {got.index(429) + 1 if 429 in got else '-'}")
    ip_limit = int(env_value("RATE_LIMIT_IP_PER_MIN") or 600)
    got = [c.get("/api/ingestion/status").status_code for _ in range(ip_limit + 5)]
    r = c.get("/api/ingestion/status")
    check(f"per-IP limit ({ip_limit}/min) -> 429 with Retry-After", 429 in got and "retry-after" in r.headers,
          f"first 429 at request {got.index(429) + 1 if 429 in got else '-'}")
    check("/health stays reachable while limited", c.get("/api/health").status_code == 200)

    # 9. monitors container does nothing while disabled
    before = psql("SELECT count(*) FROM monitor_runs")
    p = sh(DC + ["--profile", "monitors", "run", "--rm", "-T", "--no-deps", "monitors",
                 "python", "-m", "backend.monitors", "--once"])
    check("monitors (env off): nothing run", "nothing run" in p.stdout and p.returncode == 0, p.stdout.strip()[-90:])
    p = sh(DC + ["--profile", "monitors", "run", "--rm", "-T", "--no-deps", "-e", "EPHEMERIS_MONITORS_ENABLED=true",
                 "monitors", "python", "-m", "backend.monitors", "--once"])
    check("monitors (env on, DB switch off): nothing run", "database kill switch" in p.stdout, p.stdout.strip()[-90:])
    check("monitors: no ledger rows written", psql("SELECT count(*) FROM monitor_runs") == before, before)

    # 10. scheduler makes no request unless both switches are on (recording proxy, no internet route)
    net = f"{PROJECT}_dbnet"
    sh(["docker", "rm", "-f", "eph-mockproxy"])
    sh(["docker", "run", "-d", "--name", "eph-mockproxy", "--memory", "128m", "--network", net, "--entrypoint", "python",
        "ephemeris-api:local", "-m", "deploy.mock_proxy", "8888"])
    time.sleep(2)
    base_run = ["docker", "run", "--rm", "--memory", "768m", "--network", net, "--env-file", str(ROOT / "deploy/.env.production"),
                "-e", f"DATABASE_URL=postgresql://ephemeris:{env_value('POSTGRES_PASSWORD')}@db:5432/ephemeris",
                "-e", "ENV=production", "-e", "EPHEMERIS_DEPLOYMENT=public",
                "-e", "HTTPS_PROXY=http://eph-mockproxy:8888", "-e", "HTTP_PROXY=http://eph-mockproxy:8888",
                "-e", "https_proxy=http://eph-mockproxy:8888", "-e", "http_proxy=http://eph-mockproxy:8888"]

    def hits() -> int:
        return sh(["docker", "logs", "eph-mockproxy"]).stdout.count("REQ ")

    def tick(env_on: bool) -> subprocess.CompletedProcess:
        return sh(base_run + ["-e", f"EPHEMERIS_SCHEDULER_ENABLED={'true' if env_on else 'false'}",
                              "ephemeris-api:local", "python", "-m", "pipeline.scheduler", "--once"])
    p = tick(False)
    check("scheduler (env off): no request", hits() == 0, f"exit {p.returncode}; proxy saw {hits()}")
    p = tick(True)
    check("scheduler (env on, DB switch off): no request", hits() == 0, f"exit {p.returncode}; proxy saw {hits()}")
    psql("UPDATE ingestion_scheduler SET enabled = true, updated_by = 'smoke test' WHERE id = 1")
    p = tick(True)
    n = hits()
    psql("UPDATE ingestion_scheduler SET enabled = false, halted_at = NULL, halted_reason = NULL, "
         "updated_by = 'smoke test' WHERE id = 1")
    check("scheduler (both on): exactly one request, caught by the mock", n == 1,
          f"proxy saw {n}: {sh(['docker', 'logs', 'eph-mockproxy']).stdout.strip().splitlines()[-1][:80]}")
    sh(["docker", "rm", "-f", "eph-mockproxy"])
    check("scheduler service itself has the switch off", env_value("EPHEMERIS_SCHEDULER_ENABLED") == "false")

    # 11. backup -> restore round trip
    t0 = time.time()
    p = sh(DC + ["--profile", "ops", "run", "--rm", "-T", "backup"], timeout=1200)
    check("backup (pg_dump | age)", p.returncode == 0 and "[backup] done" in p.stdout,
          (p.stdout.strip().splitlines() or ["-"])[0][:90] + f"; {time.time() - t0:.0f} s")
    p = sh(["bash", str(ROOT / "deploy/restore_drill.sh"), "--key", str(R / "age.key"),
            "--backup-dir", str(ROOT / "deploy/backups")], timeout=1200)
    check("restore drill (throwaway container, counts = manifest)", p.returncode == 0 and "[drill] PASS" in p.stdout,
          " ".join(x for x in p.stdout.splitlines() if x.startswith("[drill]"))[:160])

    failed = [r for r in results if not r[1]]
    print(f"\n[smoke] {len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


# ---------------------------------------------------------------------------------------------- remote mode
PROTECTED = (("GET", "/cases"), ("GET", "/plan/v2/saved-sweeps"), ("POST", "/assistant/ask"),
             ("GET", "/entities/stats/system_logs"), ("POST", "/alerts/1/acknowledge"))


def parse_remote_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="deploy/smoke_test.sh", description="Smoke test against any base URL.")
    ap.add_argument("--base-url", required=True, help="e.g. https://ephemeris.example.org or http://127.0.0.1:8020")
    ap.add_argument("--api-prefix", default="/api", help="'/api' behind Caddy (default); '' when talking to the API directly")
    ap.add_argument("--origin", help="the site's own origin for the CORS check (default: the base URL's)")
    ap.add_argument("--no-edge", action="store_true", help="skip the Caddy header checks (direct API)")
    ap.add_argument("--skip-limits", action="store_true", help="skip the rate-limit checks (they block your IP ~1 min)")
    ap.add_argument("--expect-scheduler", choices=("on", "off"), help="also require 'scheduler on|off' in the status line")
    ap.add_argument("--allow-writes", action="store_true", help="also run the safe write checks (needs --user)")
    ap.add_argument("--user", help="analyst account for the write checks (password: SMOKE_PASSWORD or a prompt)")
    ap.add_argument("--lockout", action="store_true", help="with --allow-writes: lock --user for 15 min on purpose")
    ap.add_argument("--open-access", action="store_true",
                    help="the site runs AUTH_MODE=open (no accounts): browser-cookie checks; with --allow-writes, "
                         "two-browser isolation instead of an analyst login")
    ap.add_argument("--ca", help="CA bundle for TLS verification (default: the system store)")
    ap.add_argument("--sweep-timeout", type=int, default=600)
    a = ap.parse_args(argv)
    if a.allow_writes and not a.user and not a.open_access:
        ap.error("--allow-writes needs --user")
    if a.lockout and not a.allow_writes:
        ap.error("--lockout needs --allow-writes")
    a.base_url = a.base_url.rstrip("/")
    a.api_prefix = ("/" + a.api_prefix.strip("/")) if a.api_prefix.strip("/") else ""
    if not a.origin:
        u = httpx.URL(a.base_url)
        a.origin = f"{u.scheme}://{u.host}" + (f":{u.port}" if u.port else "")
    return a


class Browser:
    """One anonymous browser: its own client and the eph_bid cookie, sent explicitly (the cookie is Secure, so a
    cookie jar would drop it on plain http when testing locally)."""

    def __init__(self, base_url: str, verify, client: httpx.Client | None = None):
        self.c = client or httpx.Client(base_url=base_url, verify=verify, timeout=60)
        self.bid: str | None = None
        self.set_cookie = ""

    def req(self, method: str, url: str, **kw) -> httpx.Response:
        headers = dict(kw.pop("headers", {}) or {})
        if self.bid:
            headers["cookie"] = f"eph_bid={self.bid}"
        r = self.c.request(method, url, headers=headers, **kw)
        sc = r.headers.get("set-cookie", "")
        if "eph_bid=" in sc:
            self.set_cookie, self.bid = sc, sc.split("eph_bid=")[1].split(";")[0]
        return r


def open_read_checks(c: httpx.Client, api: str) -> None:
    b = Browser("", None, client=c)
    b.req("GET", f"{api}/alerts", params={"limit": 1})
    sc = b.set_cookie
    check("browser id cookie: HttpOnly, Secure, SameSite=Lax, 128-bit",
          "HttpOnly" in sc and "Secure" in sc and "SameSite=Lax" in sc and len(b.bid or "") == 22, sc[:20] + "…")
    r = b.req("GET", f"{api}/alerts", params={"limit": 1})
    check("same browser keeps its id", "eph_bid=" not in r.headers.get("set-cookie", ""))
    r = c.post(f"{api}/auth/login", json={"username": "owner", "password": "x" * 12})
    check("sign-in is off (404)", r.status_code == 404, str(r.status_code))
    r = b.req("GET", f"{api}/cases", headers={"Authorization": "Bearer not-a-token"})
    check("tokens are ignored (personal cases list, 200)", r.status_code == 200 and isinstance(r.json(), list),
          str(r.status_code))
    r = b.req("GET", f"{api}/entities/stats/system_logs")
    check("system logs closed (404)", r.status_code == 404, str(r.status_code))


def open_write_checks(a: argparse.Namespace, api: str, client: httpx.Client | None) -> None:
    import concurrent.futures as cf
    verify = a.ca or True
    A, B, C = (Browser(a.base_url, verify, client=client) for _ in range(3))
    for x in (A, B, C):
        x.req("GET", f"{api}/health/status")
    check("three browsers get three different ids", len({A.bid, B.bid, C.bid}) == 3 and None not in (A.bid, B.bid, C.bid))

    # cases are personal
    r = A.req("POST", f"{api}/cases", json={"title": "smoke case", "notes": "private to A", "alert_ids": []})
    cid = r.json().get("id") if r.status_code == 200 else None
    check("A creates a case", bool(cid), f"{r.status_code} {r.text[:80]}")
    if cid:
        mine = [x["id"] for x in A.req("GET", f"{api}/cases").json()]
        theirs = [x["id"] for x in B.req("GET", f"{api}/cases").json()]
        codes = [B.req("GET", f"{api}/cases/{cid}/alerts").status_code,
                 B.req("PATCH", f"{api}/cases/{cid}", json={"notes": "B was here"}).status_code,
                 B.req("GET", f"{api}/reports/case/{cid}").status_code,
                 B.req("DELETE", f"{api}/cases/{cid}").status_code]
        check("B cannot list, read, change, export or delete A's case (404)",
              cid in mine and cid not in theirs and codes == [404] * 4, f"A sees {cid in mine}, B sees {cid in theirs}, {codes}")
        notes = next((x.get("notes") for x in A.req("GET", f"{api}/cases").json() if x["id"] == cid), None)
        check("A's case unchanged", notes == "private to A", str(notes))

    # alert marks are personal; the shared row never changes
    lst = C.req("GET", f"{api}/alerts", params={"status": "open", "min_severity": "info", "limit": 1,
                                                    "hours": 24 * 365 * 30}).json()
    if lst:
        aid = lst[0]["id"]
        r = A.req("POST", f"{api}/alerts/{aid}/acknowledge")
        check("A acknowledges an alert (personal mark)", r.status_code == 200 and r.json().get("status") == "acknowledged",
              f"{r.status_code}")
        def status_for(x):
            for row in x.req("GET", f"{api}/alerts", params={"min_severity": "info", "limit": 5000,
                                                              "hours": 24 * 365 * 30}).json():
                if row["id"] == aid:
                    return row["status"], row.get("acknowledged_by")
            return None, None
        check("B and a fresh browser still see it open; no names shown",
              status_for(B) == ("open", None) and status_for(Browser(a.base_url, verify, client=client)) == ("open", None)
              and status_for(A) == ("acknowledged", None), f"A {status_for(A)} B {status_for(B)}")
    else:
        check("an open alert exists to test personal marks", False, "no open alert at all")

    # saved sweeps are personal; the engine is shared (one running + one queued)
    traj = json.loads((ROOT / "testpack/v2/v2_valid_550km_2h.json").read_text(encoding="utf-8"))
    w = traj["valid_liftoff_window_utc"]
    body = {"name": "smoke", "trajectory": traj, "window_start_utc": w["start"], "window_end_utc": w["end"]}
    r = A.req("POST", f"{api}/plan/v2/sweeps", json=body)
    job = r.json().get("job_id") if r.status_code == 202 else None
    check("A starts a sweep", bool(job), f"{r.status_code} {r.text[:100]}")
    with cf.ThreadPoolExecutor(2) as ex:
        fb, fc = ex.submit(B.req, "POST", f"{api}/plan/v2/sweeps", json=body), ex.submit(C.req, "POST", f"{api}/plan/v2/sweeps", json=body)
        rb, rc = fb.result(), fc.result()
    codes = sorted([rb.status_code, rc.status_code])
    busy = [x for x in (rb, rc) if x.status_code == 409]
    check("engine shared: one more queued, the third told to try again", codes == [202, 409]
          and "try again in a minute" in busy[0].text.lower() if busy else False, f"{codes} {busy[0].text[:90] if busy else ''}")
    status, t0 = None, time.time()
    while job and time.time() - t0 < a.sweep_timeout:
        status = (A.req("GET", f"{api}/plan/v2/sweeps/{job}").json().get("status") or "").lower()
        if status not in ("queued", "running"):
            break
        time.sleep(3)
    check("A's sweep finished", status == "completed", f"{status} in {time.time() - t0:.0f} s")
    check("B cannot see A's running job (404)", B.req("GET", f"{api}/plan/v2/sweeps/{job}").status_code == 404)
    time.sleep(2)
    saved = A.req("GET", f"{api}/plan/v2/saved-sweeps").json().get("sweeps", [])
    sid = saved[0]["id"] if saved else None
    b_list = [x["id"] for x in B.req("GET", f"{api}/plan/v2/saved-sweeps").json().get("sweeps", [])]
    codes = [B.req("GET", f"{api}/plan/v2/saved-sweeps/{sid}").status_code,
             B.req("GET", f"{api}/plan/v2/saved-sweeps/{sid}/export").status_code] if sid else []
    check("B cannot list, open or export A's saved sweep (404)", bool(sid) and sid not in b_list and codes == [404, 404],
          f"sweep {sid}; B lists it {sid in b_list}; {codes}")
    if cid:
        check("A deletes its own case", A.req("DELETE", f"{api}/cases/{cid}").status_code == 200)


def remote_main(argv: list[str], client: httpx.Client | None = None, password: str | None = None) -> int:
    a = parse_remote_args(argv)
    c = client or httpx.Client(base_url=a.base_url, verify=a.ca or True, timeout=30)
    api = a.api_prefix
    mode = "read-only" + (" + safe writes" if a.allow_writes else "") + (" + lockout" if a.lockout else "")
    print(f"[smoke] {a.base_url}  api prefix '{api}'  ({mode})", flush=True)

    # 1. health and status line
    r = c.get(f"{api}/health")
    check("health OK", r.status_code == 200 and r.json().get("status") == "ok" and r.json().get("db") == "ok", r.text[:80])
    r = c.get(f"{api}/health/status")
    line = r.text.strip()
    ok = r.status_code == 200 and line.startswith("ephemeris ") and " | " in line and "FAIL" not in line.split("|")[0]
    if a.expect_scheduler:
        ok = ok and f"scheduler {a.expect_scheduler}" in line
    check("status line", ok, line[:140])

    # 2. protected routes without a token (refused before anything is written); open mode: the browser checks
    if a.open_access:
        open_read_checks(c, api)
    else:
        for method, path in PROTECTED:
            r = c.request(method, api + path, json={})
            check(f"401 without token: {method} {path}", r.status_code == 401, str(r.status_code))

    # 3. docs disabled, CORS, edge headers
    for path in ("/docs", "/redoc", "/openapi.json"):
        r = c.get(api + path)
        check(f"docs disabled: {api}{path}", r.status_code == 404, str(r.status_code))
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    ok_o = c.options(f"{api}/auth/login", headers={"Origin": a.origin, **pre})
    bad_o = c.options(f"{api}/auth/login", headers={"Origin": "https://evil.example", **pre})
    check(f"CORS: {a.origin} allowed, other origin not",
          ok_o.headers.get("access-control-allow-origin") == a.origin and "access-control-allow-origin" not in bad_o.headers,
          f"own={ok_o.headers.get('access-control-allow-origin')} other={bad_o.headers.get('access-control-allow-origin')}")
    if not a.no_edge:
        h = c.get("/").headers
        csp = h.get("content-security-policy", "")
        check("security headers (HSTS, CSP frame-ancestors 'none', nosniff, DENY, referrer, no Server)",
              "max-age=31536000" in h.get("strict-transport-security", "") and "frame-ancestors 'none'" in csp
              and h.get("x-content-type-options") == "nosniff" and h.get("x-frame-options") == "DENY"
              and h.get("referrer-policy") == "strict-origin-when-cross-origin" and "server" not in h,
              f"server={h.get('server')}")

    # 4. safe writes (explicit flag only)
    if a.allow_writes and a.open_access:
        open_write_checks(a, api, client)
    elif a.allow_writes:
        pw = password if password is not None else (os.environ.get("SMOKE_PASSWORD") or getpass.getpass(f"password for {a.user}: "))
        r = c.post(f"{api}/auth/login", json={"username": "alice", "password": "alice123"})
        check("alice cannot log in", r.status_code == 401, str(r.status_code))
        r = c.post(f"{api}/auth/login", json={"username": a.user, "password": pw})
        token = r.json().get("access_token") if r.status_code == 200 else None
        check(f"analyst login ({a.user})", bool(token), str(r.status_code))
        if token:
            auth = {"Authorization": f"Bearer {token}"}
            traj = json.loads((ROOT / "testpack/v2/v2_valid_550km_2h.json").read_text(encoding="utf-8"))
            w = traj["valid_liftoff_window_utc"]
            body = {"name": "smoke", "trajectory": traj, "window_start_utc": w["start"]}
            end8 = w["start"].replace("T00:00:00", "T08:00:00")      # declared window widened, so the limit refuses it
            wide = {**traj, "valid_liftoff_window_utc": {**w, "end": end8}}
            r = c.post(f"{api}/plan/v2/sweeps", headers=auth, json={**body, "trajectory": wide, "window_end_utc": end8})
            check("8 h window refused (over the deployment's limit)", r.status_code == 422 and "limit" in r.text,
                  f"{r.status_code} {r.text[:120]}")
            r = c.post(f"{api}/plan/v2/sweeps", headers=auth, json={**body, "window_end_utc": w["end"]})
            job = r.json().get("job_id") if r.status_code == 202 else None
            check("2 h sweep accepted", bool(job), f"{r.status_code} {r.text[:120]}")
            r2 = c.post(f"{api}/plan/v2/sweeps", headers=auth, json={**body, "name": "smoke2", "window_end_utc": w["end"]})
            check("second sweep for the same user refused while one is active", r2.status_code in (409, 429), str(r2.status_code))
            status, t0 = None, time.time()
            while job and time.time() - t0 < a.sweep_timeout:
                status = (c.get(f"{api}/plan/v2/sweeps/{job}", headers=auth).json().get("status") or "").lower()
                if status not in ("queued", "running"):
                    break
                time.sleep(3)
            check("sweep finished", status in ("done", "completed", "succeeded", "finished"), f"{status} in {time.time() - t0:.0f} s")
            if not a.skip_limits:
                user_limit = int(os.environ.get("RATE_LIMIT_USER_PER_MIN") or 300)
                got = [c.get(f"{api}/plan/v2/saved-sweeps", headers=auth).status_code for _ in range(user_limit + 5)]
                check(f"per-user limit ({user_limit}/min) -> 429", 429 in got and got.index(429) <= user_limit + 1,
                      f"first 429 at request {got.index(429) + 1 if 429 in got else '-'}")
        if a.lockout:
            codes = [c.post(f"{api}/auth/login", json={"username": a.user, "password": "wrong-password-x"}).status_code
                     for _ in range(6)]
            locked = c.post(f"{api}/auth/login", json={"username": a.user, "password": pw}).status_code
            check("lockout after 5 failures (even the right password is refused)",
                  codes[:5] == [401] * 5 and codes[5] == 429 and locked == 429, f"{codes} then {locked}")
            print(f"[smoke] {a.user} is now locked for LOGIN_LOCKOUT_MINUTES; unlock on the server with "
                  f"`python -m backend.accounts unlock {a.user}` or wait.")

    # 5. rate limits last: they block this client's IP for up to a minute
    if not a.skip_limits:
        budget = int(os.environ.get("RATE_LIMIT_UPSTREAM_PER_MIN") or 30)
        got = [c.get(f"{api}/public/apod").status_code for _ in range(budget + 2)]
        check(f"route budget: /public/apod {budget}/min -> 429", 429 in got and got.index(429) <= budget,
              f"first 429 at request {got.index(429) + 1 if 429 in got else '-'}")
        ip_limit = int(os.environ.get("RATE_LIMIT_IP_PER_MIN") or 600)
        got = [c.get(f"{api}/ingestion/status").status_code for _ in range(ip_limit + 5)]
        r = c.get(f"{api}/ingestion/status")
        check(f"per-IP limit ({ip_limit}/min) -> 429 with Retry-After", 429 in got and "retry-after" in r.headers,
              f"first 429 at request {got.index(429) + 1 if 429 in got else '-'}")
        check("/health stays reachable while limited", c.get(f"{api}/health").status_code == 200)

    failed = [r for r in results if not r[1]]
    print(f"\n[smoke] {len(results) - len(failed)}/{len(results)} checks passed ({mode})")
    print("[smoke] not checked here (run on the server): deploy.check, rows added at startup, scheduler and "
          "monitors silent, backup + restore drill")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(remote_main(sys.argv[1:]) if any(x.startswith("--base-url") for x in sys.argv[1:]) else main())
