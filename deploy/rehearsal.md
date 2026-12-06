# Local rehearsal of the production stack

Runs `deploy/docker-compose.prod.yml` on the laptop (amd64, Docker Desktop) exactly as on the VM, except:
- Caddy uses `tls internal` (its own local CA) for `localhost`;
- ports are 8080/8443;
- the compose project is `ephemeris-rehearsal`, so it never touches another project's containers or volumes;
- the secrets are generated for the run.

```bash
deploy/rehearse.sh up      # env + keys, build images, load the newest seed (deploy/seed), verify, start, user `smoke`
deploy/smoke_test.sh       # every check, one PASS/FAIL line each
deploy/rehearse.sh down    # remove the rehearsal containers and volumes (rehearsal data only)
```

`rehearse.sh up` writes `deploy/.env.production` (first line `# REHEARSAL`) from the template and
`deploy/.rehearsal/` (throwaway age key, the `smoke` password, a manifest copy). It refuses to overwrite an env file
without the rehearsal mark. All of these are git- and docker-ignored; delete them after `down`.

Nothing in the rehearsal reaches CelesTrak, Space-Track, Google or a cloud:
- the scheduler and monitors stay switched off;
- the scheduler probe runs only on the internal network, against `deploy/mock_proxy.py`;
- the assistant has no key.

What the smoke test checks:

| # | Check |
|---|---|
| 1 | `/api/health` 200 with DB ok over HTTPS verified against Caddy's CA; `/api/health/status` line |
| 2 | protected routes answer 401 without a token (cases, saved sweeps, assistant, system logs, alert actions) |
| 3 | only the `smoke` account exists; `alice` cannot log in |
| 4 | startup added no rows (entities, element sets, alerts, SATCAT, ingestion ledger = seed manifest; no cases) |
| 5 | HSTS, CSP with `frame-ancestors 'none'`, nosniff, X-Frame-Options, Referrer-Policy, no Server header; CORS grants only `https://$DOMAIN`; `/api/docs`, `/api/redoc`, `/api/openapi.json` 404 |
| 6 | `python -m deploy.check` passes inside the api container |
| 7 | analyst login; 8 h sweep refused (4 h limit); 2 h V2 sweep accepted, a second one for the same user refused, the sweep finishes |
| 8 | 5 failed logins lock the account (429 even with the right password); per-user and per-IP limits return 429 with Retry-After; `/health` stays reachable |
| 9 | monitors container: "nothing run" with the env switch off, and with the env switch on but the DB switch off; no ledger rows |
| 10 | scheduler container on the internal network with a recording proxy: 0 requests with the env switch off, 0 with env on + DB off, exactly 1 (caught by the mock) with both on; the service's own switch is off |
| 11 | `backup` service (pg_dump → age) then `restore_drill.sh` into a throwaway container: counts equal the manifest |

What the rehearsal cannot show (only the VM can): Let's Encrypt issuance for the real domain, the arm64 images
running natively (they are proven under QEMU), Oracle's security list and iptables, and uploads to real object
storage (rclone is tested against a local-path target).
