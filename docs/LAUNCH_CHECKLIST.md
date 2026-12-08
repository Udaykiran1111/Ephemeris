# Launch checklist

Tick every line before sharing the address. "VM" lines run on the VM in `/opt/ephemeris` with the `dc` alias
(DEPLOY_ORACLE.md step 7).

## Before deploying (laptop)

- [ ] Full test suite passes and `npm run build` passes on the release commit; the release is tagged.
- [ ] `deploy/smoke_test.sh` passed on the laptop rehearsal (`deploy/rehearsal.md`).
- [ ] Seed built with `deploy/make_seed.sh` and `deploy/verify_seed.sh` → 30/30.
- [ ] Age key pair made; private key in the password manager **and** one other safe place.

## Infrastructure

- [ ] Security list: only TCP 80 and 443 from anywhere, and 22 from your IP only. There is no rule for 22 from
      0.0.0.0/0 and no database port.
- [ ] From the laptop, `nmap -Pn -p 22,80,443,5432,8000 <VM IP>` (or https://www.yougetsignal.com/tools/open-ports/)
      shows only 80/443 open, plus 22 from your own IP.
- [ ] DNS A record points at the VM (`nslookup <domain>`); no stale AAAA record.
- [ ] Instance metadata service set to **Version 2 only**; on the VM the v1 `curl` in DEPLOY_ORACLE step 3 answers 404.
- [ ] Boot volume 100 GB; `df -h /` below 30 % used.
- [ ] Optional: reserved public IP; account upgraded to Pay As You Go with a $1 budget alert (idle reclamation).

## Secrets and accounts

- [ ] `ls -l deploy/.env.production` shows `-rw-------`; a copy is in the password manager.
- [ ] `JWT_SECRET` and `POSTGRES_PASSWORD` freshly generated on the VM, not reused from the laptop.
- [ ] `grep -c . deploy/.env.production.example`: the template in git has no values for secrets.
- [ ] No Space-Track variable set; `EPHEMERIS_OWNER_USER_ID` empty.
- [ ] `dc exec api python -m backend.accounts list` shows only real analysts. There is no `alice`, `bob` or
      `_timing_test`; startup refuses those names anyway.
- [ ] The first admin can log in. Five wrong passwords lock the account (`unlock` works).

## The site (from a browser / laptop)

- [ ] `https://<domain>` loads with a valid certificate (padlock, issued by Let's Encrypt or ZeroSSL).
- [ ] `curl -sI https://<domain>` shows `strict-transport-security`, `content-security-policy` (with
      `frame-ancestors 'none'`), `x-content-type-options: nosniff` and `referrer-policy`.
- [ ] `curl -s -o /dev/null -w "%{http_code}" https://<domain>/api/docs` → `404`, and the same for `/api/openapi.json`.
- [ ] `curl -s -o /dev/null -w "%{http_code}" https://<domain>/api/cases` → `401`.
- [ ] `https://<domain>/api/health` → `{"status":"ok","db":"ok"}`; `/api/health/status` starts with `ephemeris OK`.
- [ ] Footer and landing page link to "What this is and isn't", Terms and Privacy, and the pages read correctly.
- [ ] One Plan sweep (≤ 4 h window) completes. A second start while it runs is refused, as is a 7th in one hour.
- [ ] Assistant answers. Without a Gemini key it says the answer comes from the offline records.

## Data

- [ ] `dc exec db psql -U ephemeris -d ephemeris -Atc "SELECT count(*) FROM tle_history WHERE source <> 'celestrak'"` → `0`.
- [ ] `dc exec api python -m deploy.check` → four `PASS` lines (environment, public deployment check,
      production database checks, migrations up to date).

## Operations

- [ ] `systemctl list-timers 'ephemeris-*'` shows the backup (03:15 UTC) and disk-alert (hourly) timers.
- [ ] A backup exists in `deploy/backups/daily`, and, if configured, in the bucket (`dc --profile ops run --rm
      --entrypoint rclone backup lsf oci:ephemeris-backups/daily`).
- [ ] `deploy/restore_drill.sh --key ~/age.key` on the VM → `[drill] PASS`; key removed afterwards.
- [ ] UptimeRobot: both monitors green, alert e-mail confirmed (MONITORING.md).
- [ ] Optional: ntfy test message received.
- [ ] Scheduler: both switches on and the first tick succeeded (`/api/health/status` shows `scheduler on` and a
      fresh "last success"). Launch feeds only after a clean day.
- [ ] Monitors: still off (turn on later, DEPLOY_ORACLE.md step 14).
- [ ] RUNBOOK.md printed or bookmarked; the owner knows where the age key and env copy are.
