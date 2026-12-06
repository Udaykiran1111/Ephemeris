# Ephemeris runbook (production VM)

Everything runs from the checkout at `/opt/ephemeris` as user `ubuntu`. Every command below uses this shorthand
(put it in `~/.bashrc` once):

```bash
alias dc='docker compose -f /opt/ephemeris/deploy/docker-compose.prod.yml --env-file /opt/ephemeris/deploy/.env.production'
cd /opt/ephemeris
```

First installation: [DEPLOY_ORACLE.md](DEPLOY_ORACLE.md). Secrets never go into chat, tickets, git or logs.

---

## 1. Backups

What runs: the systemd timer `ephemeris-backup.timer` starts `dc --profile ops run --rm -T backup` every night at
03:15 UTC (`deploy/backup.sh` in the `ephemeris-tools` image):

- `pg_dump -Fc` of the database is streamed straight into `age -r $BACKUP_AGE_RECIPIENT` (no plaintext on disk)
  → `deploy/backups/daily/ephemeris_<UTC>.dump.age`, with a `.sha256` (of the encrypted file) and a `.json`
  manifest (row counts, migrations).
- Sundays (UTC) a copy also goes to `deploy/backups/weekly/`.
- Retention: `BACKUP_KEEP_DAILY` (7) daily and `BACKUP_KEEP_WEEKLY` (4) weekly, locally and on
  `BACKUP_RCLONE_TARGET` (object storage, `rclone copy`, same pruning).
- On failure: non-zero exit (visible in `systemctl status ephemeris-backup`) and, if `ALERT_WEBHOOK_URL` is set,
  a message there.

Check it:

```bash
systemctl list-timers ephemeris-backup.timer        # next / last run
journalctl -u ephemeris-backup -n 20 --no-pager     # last run's output ("[backup] done")
ls -lh deploy/backups/daily | tail -3
```

Run one now: `sudo systemctl start ephemeris-backup` (or `dc --profile ops run --rm backup`).

The **age private key** (`AGE-SECRET-KEY-1...`) is the only way to read a backup. It lives in the owner's password
manager and on the owner's laptop, **never on the VM**. Losing it makes every backup useless.

## 2. Restore

Copy the private key to the VM only for the restore, then delete it.

```bash
# 0. key onto the VM (from the laptop): scp age.key ubuntu@VM:/home/ubuntu/age.key ; then on the VM:
chmod 600 ~/age.key
export AGE_KEY_FILE=$HOME/age.key

# 1. prove the file restores, without touching the site (scratch database next to the live one):
dc --profile ops run --rm restore latest ephemeris_restore_check
#    prints "sha256 OK", the restore time and row counts; compare with the .json manifest.
#    A specific file:  ... restore /backups/daily/ephemeris_20270101T0315Z.dump.age ephemeris_restore_check
#    From object storage (VM lost its disk):  ... restore remote:daily/ephemeris_20270101T0315Z.dump.age ephemeris_restore_check
dc exec db psql -U ephemeris -d postgres -c "DROP DATABASE ephemeris_restore_check"

# 2. replace the live database (downtime of a few minutes):
dc stop web api scheduler monitors
dc --profile ops run --rm restore latest ephemeris --replace
dc run --rm migrate                      # brings an older backup up to the current schema
dc up -d                                 # + `dc --profile monitors up -d` if monitors were running

# 3. remove the key again
shred -u ~/age.key; unset AGE_KEY_FILE
```

After a restore, check `https://$DOMAIN/api/health/status` ([MONITORING.md](MONITORING.md)).

## 3. Restore drill (monthly, and after any change to backup.sh / restore.sh)

`deploy/restore_drill.sh` starts a throwaway Postgres container on its own Docker network, restores a backup into
it with the tools image (sha256 → decrypt → `pg_restore`), compares row counts with the manifest, prints the
timings and removes everything. The running site is untouched.

```bash
deploy/restore_drill.sh --key ~/age.key                     # newest daily backup in deploy/backups
deploy/restore_drill.sh --key ~/age.key --file /backups/weekly/ephemeris_20270103T0315Z.dump.age
shred -u ~/age.key
```

Tested on the laptop (2026-12-06), seed-sized database (71,354 entities, 1,025,498 element sets, 41,042 alerts):
backup 41–43 s → 134 MB encrypted; drill total **20 s** (database up 3 s, sha256 + decrypt + `pg_restore` 17 s),
all row counts equal to the manifest. Expect roughly 2–3× longer on the 2-OCPU VM.

## 4. Rebuild from nothing

When the VM is gone (reclaimed, deleted, disk lost) or a fresh host is wanted. Needs: the git repository, a copy of
`deploy/.env.production` (password manager), the age private key, and either the object-storage backups or the
seed file.

1. Create the VM, network, DNS and Docker exactly as in [DEPLOY_ORACLE.md](DEPLOY_ORACLE.md) steps 1–6.
   If the public IP changed, update the DNS A record first and wait until `dig +short $DOMAIN` shows it.
2. `sudo git clone <repo> /opt/ephemeris && sudo chown -R ubuntu: /opt/ephemeris`, check out the release tag.
3. Put `deploy/.env.production` back (`chmod 600`), and `deploy/rclone/rclone.conf` (`chmod 600`) if backups are
   on object storage. Create the backup directory: `mkdir -p deploy/backups && sudo chown 10003:10003 deploy/backups && sudo chmod 700 deploy/backups`.
4. Build and start only the database: `dc build && dc up -d db`.
5. Data, one of:
   - **from the newest backup** (normal case):
     `AGE_KEY_FILE=~/age.key dc --profile ops run --rm restore remote:daily/<newest file> ephemeris --replace`
     (list files with `dc --profile ops run --rm --entrypoint rclone backup lsf "$BACKUP_RCLONE_TARGET/daily"`);
   - **from the seed** (no backup survives): DEPLOY_ORACLE.md step 9.
6. `dc up -d` (migrate runs first, then api, scheduler, web). Caddy obtains a new certificate on its own.
7. `curl -fsS https://$DOMAIN/api/health`; log in with an existing analyst account (accounts are in the backup;
   after a seed load create the first analyst again, DEPLOY_ORACLE.md step 10).
8. Re-install the timers (DEPLOY_ORACLE.md step 11), re-enable the scheduler / monitors if they were on, and run a
   backup by hand (`sudo systemctl start ephemeris-backup`). Delete the key copy: `shred -u ~/age.key`.

Time: about 45–60 minutes, most of it creating the VM and the first image build (~10 min on the VM).

## 5. Update to a new release

Images are tagged with `EPHEMERIS_VERSION`, so the previous release's images stay on the VM for a rollback.

```bash
# laptop: tests + frontend build pass, then
git tag v2027.01.10 && git archive --format=tar.gz -o ephemeris-v2027.01.10.tar.gz v2027.01.10
scp -i ~/.ssh/ephemeris_oci ephemeris-v2027.01.10.tar.gz ubuntu@VM:~/releases/

# VM
sudo systemctl start ephemeris-backup                         # fresh backup first (note its file name)
grep ^EPHEMERIS_VERSION deploy/.env.production                # note the current version (for a rollback)
tar -xzf ~/releases/ephemeris-v2027.01.10.tar.gz -C /opt/ephemeris
sed -i 's/^EPHEMERIS_VERSION=.*/EPHEMERIS_VERSION=v2027.01.10/' deploy/.env.production
dc build && dc up -d                                          # migrate runs first, then api / scheduler / web
dc --profile monitors up -d monitors                          # only if monitors are on
curl -fsS https://$(grep ^DOMAIN= deploy/.env.production | cut -d= -f2)/api/health/status
```

The release notes say if it contains a migration (`dc run --rm migrate python -m deploy.migrate status` shows it
before `dc up -d`). Keep the last two releases' images; remove older ones with
`docker image rm ephemeris-api:<old> ephemeris-web:<old> ephemeris-tools:<old>`.

## 6. Roll back

```bash
# VM
tar -xzf ~/releases/ephemeris-<previous>.tar.gz -C /opt/ephemeris
sed -i 's/^EPHEMERIS_VERSION=.*/EPHEMERIS_VERSION=<previous>/' deploy/.env.production
dc up -d                         # the previous images still exist: no rebuild
```

If the failed release applied a migration, the older code may not match the newer schema. Restore the backup
taken right before the update (section 2, "replace the live database"). Data written since that backup is then
lost: tell the analysts.

## 7. Clear a scheduler halt

The scheduler halts itself after CelesTrak answers 429 (too many requests) or a real 403. It then makes no
request until you clear it. Find the cause first.

```bash
# VM
dc exec api python -m pipeline.scheduler --status           # shows halted_at and halted_reason
dc logs --since 24h scheduler | tail -40
```

- 429 / 403: we asked too often, or CelesTrak is blocking the VM's IP. Wait several hours, and check the
  CelesTrak site for notices. Do not clear the halt in the same hour.
- Then clear it:

```bash
dc exec db psql -U ephemeris -d ephemeris -c "UPDATE ingestion_scheduler SET halted_at = NULL, halted_reason = NULL, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
```

- Watch the next tick: `dc logs -f scheduler` (Ctrl-C to leave). A stuck "running" row is handled by
  `dc exec api python -m pipeline.scheduler --recover-stuck` (dry run; add `--apply`); see docs/scheduler.md.

To stop ingestion completely: set `EPHEMERIS_SCHEDULER_ENABLED=false` and run `dc up -d scheduler`.

## 8. Rotate secrets

Generate new values on the VM; never paste them into chat or tickets. Update the password-manager copy of
`deploy/.env.production` afterwards.

| Secret | How |
|---|---|
| `JWT_SECRET` | `openssl rand -base64 48` → edit env → `dc up -d api`. Everyone is logged out. |
| `POSTGRES_PASSWORD` | `dc exec db psql -U ephemeris -d postgres` → `\password ephemeris` (type the new value twice) → `\q`; put the same value in the env file → `dc up -d` (recreates api, scheduler, migrate settings; backups pick it up on the next run). |
| `GEMINI_API_KEY` | create a new key in AI Studio, delete the old one there → edit env → `dc up -d api`. |
| Backup age key | laptop `age-keygen -o new.key` → new `BACKUP_AGE_RECIPIENT` in env. Keep the **old** private key until the last backup made with it has aged out (4 weeks). |
| Object-storage key | Oracle profile → Customer secret keys → generate new → edit `deploy/rclone/rclone.conf` (`sudo nano`) → run a backup → delete the old key in Oracle. |
| Analyst password | `dc exec api python -m backend.accounts reset-password NAME` (`disable NAME` for leavers). |
| SSH key | new key pair on the laptop → append the `.pub` line to `~/.ssh/authorized_keys` on the VM → test login with it → delete the old line. |

If a secret leaked: rotate it first, then check `dc logs api | grep -i login` and the audit log
(`dc exec db psql -U ephemeris -d ephemeris -c "SELECT occurred_at, actor, action FROM audit_log ORDER BY id DESC LIMIT 50"`).

## 9. VM reclaimed or gone

Oracle can **stop** an Always Free VM that stays mostly idle for 7 days (CPU, network and memory low). It
can also reclaim capacity, and accounts can be closed.

1. Console → Compute → Instances. If the VM shows **Stopped**, press **Start**. Everything (Docker volumes,
   certificates, backups) is on the boot volume, and the containers come back by themselves
   (`restart: unless-stopped`). Check `deploy/status.sh`.
2. To prevent it, upgrade the account to Pay As You Go: idle reclamation does not apply there, and Always Free
   resources stay free (DEPLOY_ORACLE.md step 3.9).
3. If the VM or its boot volume is gone: section 4, "Rebuild from nothing", from the object-storage backup. If
   the public IP changed (no reserved IP), update the DNS A record first.
