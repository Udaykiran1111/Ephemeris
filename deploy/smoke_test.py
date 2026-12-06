"""Smoke test of the running production stack (the laptop rehearsal: deploy/rehearse.sh up). One line per check.

    deploy/smoke_test.sh            (= python -m deploy.smoke_test)

Talks to https://localhost:8443 through Caddy (TLS verified against Caddy's local CA), and to the containers with
`docker compose -p ephemeris-rehearsal`. Writes only to the rehearsal database. No external network calls: the
scheduler probe runs on the internal network against a recording mock proxy.
"""
from __future__ import annotations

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
    r = c.post("/api/plan/v2/sweeps", headers=auth, json={"name": "smoke", "trajectory": traj,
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
        status = s.get("status")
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


if __name__ == "__main__":
    sys.exit(main())
