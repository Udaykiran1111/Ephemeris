# Deploying Ephemeris on an Oracle Cloud Always Free Arm VM

Written for someone who has not done this before. Follow the steps in order. Commands in grey boxes are typed
either on **your laptop** (marked "laptop") or on **the VM** (marked "VM"). Nothing here costs money if you stay
inside the Always Free limits (one Ampere A1 VM with 2 OCPU / 12 GB, a 100 GB boot volume, 20 GB object
storage).

Time: about 1.5 hours, half of it waiting for builds and DNS.

**You need**
- an Oracle Cloud account (cloud.oracle.com, "Sign up"; a card is needed for identity checks only);
- a domain name you control (any registrar), e.g. `ephemeris.example.org`, **or** for the first deployment a free
  DuckDNS or sslip.io host name (step 5, "No domain yet");
- on the laptop: this repository with all tests passing, `ssh`, `scp`, and `age` (from age-encryption.org,
  or `winget install FiloSottile.age` on Windows);
- the clean seed made with `deploy/make_seed.sh` **on deploy day**, which has passed `deploy/verify_seed.sh`
  (step 7, "Rebuild the seed"). That gives three files in `deploy/seed/`: `.dump`, `.dump.sha256` and
  `.dump.manifest.json`.

Terms used below: **VCN** = the VM's private network in Oracle; **security list** = Oracle's firewall for it.
After launch, the day-to-day work is in [RUNBOOK.md](internal/RUNBOOK.md) and [MONITORING.md](internal/MONITORING.md); the
go-live checks are in [LAUNCH_CHECKLIST.md](internal/LAUNCH_CHECKLIST.md).

## Go-live order (cutover from the laptop)

Do these in this order. The site is not announced until step G6.

| # | What | Where |
|---|---|---|
| G1 | Rebuild and verify the seed **on deploy day** | step 7, "Rebuild the seed" |
| G2 | Deploy: steps 1–9 (VM, network, DNS or a free host name, Docker, files, secrets, seed, first start) and step 11 (timers) | below |
| G3 | **Smoke test from the laptop** with `--base-url --open-access`, scheduler still off: read-only, then safe writes as three anonymous browsers (isolation) | step 10a |
| G4 | Open access (default, `AUTH_MODE=open`): skip. Only with `AUTH_MODE=login`: create the first analyst and sign in once | step 10 |
| G5 | Turn on the VM scheduler. After its first successful `active` fetch, **disable the laptop's task `Ephemeris\IngestionTick`**, so only one machine fetches | step 12; RUNBOOK 10 and 11 |
| G6 | Uptime monitors (step 13), then announce the address | step 13 |

If any smoke check fails at G3, stop there: RUNBOOK 12, "Smoke test failed". Do not create analysts or
announce anything until the whole smoke test passes.

---

## 1. Create the network (VCN) and open only 80/443 (+ SSH from your IP)

1. Find your laptop's public IP. Open https://ifconfig.me in a browser and note it, e.g. `203.0.113.7`.
2. Oracle console (cloud.oracle.com) → top-left menu ☰ → **Networking → Virtual cloud networks**.
3. Check that the **region** at the top right is the one you want, ideally your Always Free home region.
4. **Start VCN Wizard** → **Create VCN with Internet Connectivity** → **Start VCN Wizard**.
   - VCN name `ephemeris-vcn`; keep the default CIDR blocks → **Next** → **Create**.
5. Open the new VCN → **Security Lists** (left) → **Default Security List for ephemeris-vcn** → **Ingress Rules**.
   - **Delete** the rule "Source 0.0.0.0/0, TCP, destination port 22". (SSH should not be open to the world.)
   - **Add Ingress Rules**: add these three rules, with Source Type **CIDR** and stateless left unchecked.

     | Source CIDR | IP protocol | Destination port range |
     |---|---|---|
     | `203.0.113.7/32` (your IP from step 1, with `/32`) | TCP | `22` |
     | `0.0.0.0/0` | TCP | `80` |
     | `0.0.0.0/0` | TCP | `443` |

   - Optional: add `0.0.0.0/0`, UDP, `443` for HTTP/3.
   - Leave the two ICMP rules in place. Do not add any other port: the database is never reachable from outside.
6. If your home IP changes later, edit the port-22 rule. You can still reach the VM through the browser via
   **Instance → Console connection** (Cloud Shell) if you are locked out.

## 2. Make an SSH key (laptop)

```bash
# laptop (PowerShell or Git Bash)
ssh-keygen -t ed25519 -f ~/.ssh/ephemeris_oci -C ephemeris-vm
# press Enter twice for no passphrase, or set one (better)
cat ~/.ssh/ephemeris_oci.pub        # this one line is the PUBLIC key you paste into Oracle
```

Never copy or paste the file without `.pub`: that is the private key.

## 3. Create the VM (Arm Flex shape)

1. ☰ → **Compute → Instances** → **Create instance**.
2. Name: `ephemeris`.
3. **Image and shape** → **Edit**:
   - **Change image** → **Ubuntu** → **Canonical Ubuntu 24.04** (the aarch64 build is selected automatically
     for Ampere) → **Select image**.
   - **Change shape** → **Virtual machine** → **Ampere** → **VM.Standard.A1.Flex** → set **OCPUs = 2** and
     **Memory = 12 GB** → **Select shape**. The "Always Free-eligible" label must be shown.
4. **Networking**: select `ephemeris-vcn` and its **public subnet**. Keep **Automatically assign public IPv4
   address** on.
5. **Add SSH keys** → **Paste public keys** → paste the line from step 2.
6. **Boot volume** → **Specify a custom boot volume size** → `100` GB. That is within the free 200 GB total. The
   database is about 1 GB and backups are ~140 MB each.
7. **Create**. After 1–3 minutes the state is **Running**. Copy the **Public IP address**, e.g. `198.51.100.20`.
   - If you see "Out of capacity for shape VM.Standard.A1.Flex", try another **Availability domain** in step 4,
     or try again later. This is common and not your fault.
8. Optional but recommended: make the IP permanent. On the instance page → **Attached VNICs** → the VNIC →
   **IPv4 Addresses** → **Edit** → **Reserved public IP** → create one. Then the address survives re-creating the
   VM.
9. Recommended: avoid idle reclamation. Oracle may stop an Always Free VM that stays almost idle for 7 days, and
   Ephemeris is often near idle. Upgrading the account to **Pay As You Go** stops this, and you are still not
   charged while you stay inside the Always Free limits. Do it under ☰ → **Billing → Upgrade and manage
   payment**, and set a budget alert of $1 under ☰ → **Billing → Budgets**. Your decision. See RUNBOOK "VM
   reclaimed".

Test the login (laptop):

```bash
ssh -i ~/.ssh/ephemeris_oci ubuntu@198.51.100.20
```

Answer `yes` to the fingerprint question. You are now "on the VM".

**Instance metadata service: Version 2 only** (security audit S-12). The legacy (v1) metadata endpoints answer
any process on the VM, including a container, without a header. Turn them off:

1. ☰ → **Compute → Instances** → click `ephemeris`.
2. On the **Instance information** tab, find **Instance metadata service** (it shows **Versions 1 and 2**) and click
   **Edit** next to it.
3. Select **Version 2 only** → **Save changes**. The VM does not restart.
4. Check it on the VM:

```bash
# VM: v1 must now be refused (404), v2 with its header must work (200)
curl -s -o /dev/null -w "v1 %{http_code}
" http://169.254.169.254/opc/v1/instance/
curl -s -o /dev/null -w "v2 %{http_code}
" -H "Authorization: Bearer Oracle" http://169.254.169.254/opc/v2/instance/
```

   Expect `v1 404` and `v2 200`. If the console offers no **Edit** link there, use **More actions → Edit** on the
   instance page → **Show advanced options** → **Instance metadata service** → **Version 2 only** → **Save**.

## 4. Open 80/443 in the VM's own firewall (VM)

Oracle's Ubuntu images ship with an iptables firewall that allows only SSH, on top of the security list.

```bash
# VM
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p udp --dport 443 -j ACCEPT
sudo netfilter-persistent save
sudo apt-get update && sudo apt-get -y upgrade && sudo reboot      # then ssh in again after ~1 minute
```

## 5. DNS: point the domain at the VM

At your domain registrar's DNS settings, add an **A record**:

| Type | Name / host | Value | TTL |
|---|---|---|---|
| A | `ephemeris` (for `ephemeris.example.org`), or `@` for the bare domain | the VM's public IP | 300 |

If there is an **AAAA** record for that name, delete it, unless you also set up IPv6. Check from the laptop:
`nslookup ephemeris.example.org` must show the VM's IP. This can take from 5 minutes to an hour. HTTPS
certificates (step 9) need it.

### No domain yet: a free DuckDNS or sslip.io host name

The first deployment does not need a bought domain. Caddy gets a normal Let's Encrypt certificate for either of
these through port 80 (the HTTP challenge). Caddy needs no plugin and no DNS token.

**DuckDNS (recommended):**
1. Go to https://www.duckdns.org and sign in (GitHub, Google, Reddit or X account).
2. Under **domains**, type a name, e.g. `ephemeris-ab12`, then **add domain**.
3. In **current ip** for that line, type the VM's reserved public IP (step 3.8), then **update ip**. With a
   reserved IP you never need DuckDNS's update script.
4. Check from the laptop: `nslookup ephemeris-ab12.duckdns.org` shows the VM's IP.
5. Your host name is `ephemeris-ab12.duckdns.org`.

**sslip.io (no sign-up):** the name already contains the IP: `198-51-100-20.sslip.io` resolves to
`198.51.100.20`. Use the VM's reserved IP with dashes. Nothing to register; check it with `nslookup`. The name
changes if the IP changes, and Let's Encrypt's weekly limits may be shared with other users of the service. If
`dc logs web` shows "too many certificates" or "rateLimited", switch to DuckDNS.

**Caddy setup, either way:** put the host name in the env file in step 8 as `DOMAIN=ephemeris-ab12.duckdns.org`
(no `https://`, no slash). Nothing else changes. The Caddyfile serves `{$DOMAIN}`, and the compose file sets
`PUBLIC_ORIGIN=https://$DOMAIN` for CORS and the production checks. Everywhere below, use your host name in
place of `ephemeris.example.org`.

**Moving to a real domain later:** add its A record (above), change `DOMAIN=` in `deploy/.env.production`, then run
`dc up -d web api` (both are recreated with the new name; Caddy gets the new certificate on the first request).
Re-run the smoke test with the new `--base-url` and update the UptimeRobot monitors. Sessions stay valid; users
just need the new address.

## 6. Install Docker (VM)

```bash
# VM: Docker's official apt repository (arm64 is picked automatically)
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker ubuntu
exit                                                    # log out and ssh in again so the group applies
docker run --rm hello-world                             # VM: must print "Hello from Docker!"
```

Limit log sizes (Docker and the system journal):

```bash
# VM (after step 7, which puts the files in /opt/ephemeris)
sudo cp /opt/ephemeris/deploy/docker-daemon.json /etc/docker/daemon.json
sudo mkdir -p /etc/systemd/journald.conf.d
sudo cp /opt/ephemeris/deploy/journald-ephemeris.conf /etc/systemd/journald.conf.d/ephemeris.conf
sudo systemctl restart docker systemd-journald
```

## 7. Copy the files (laptop → VM)

The code goes as a release archive of a tagged commit. Secrets and the seed are copied separately; neither is
in git.

### Rebuild the seed on deploy day (laptop)

The catalogue changes every day, so build the seed **the same day** you deploy. An older seed works, but the VM
then starts with stale element sets and alerts that the scheduler has to catch up on. Docker and the
`ephemeris1-db` container must be running. The build needs about 3 GB free on the Docker disk: check C: first.

```bash
# laptop, Git Bash, in the repository
deploy/make_seed.sh --from-db ephemeris
#   reads the live DB with pg_dump only; builds and drops a temporary database; prints the new file name
ls -t deploy/seed/*.dump | head -1                     # e.g. deploy/seed/ephemeris_seed_20261215T0800Z.dump
deploy/verify_seed.sh deploy/seed/ephemeris_seed_20261215T0800Z.dump
#   must end with "32/32 checks passed": no Space-Track rows, no users (no alice), no cases or audit rows,
#   counts equal to the manifest. Stop if anything else is printed.
```

Use the new file name in the `scp` below and as `SEED=` in step 9. The VM's first scheduler due times come from
the ingestion ledger inside this seed (step 12, RUNBOOK 10).

```bash
# laptop, in the repository, after tests + build pass
git tag v2026.12.06                                    # any name; it becomes the image version
git archive --format=tar.gz -o ephemeris-v2026.12.06.tar.gz v2026.12.06
scp -i ~/.ssh/ephemeris_oci ephemeris-v2026.12.06.tar.gz ubuntu@198.51.100.20:~/
scp -i ~/.ssh/ephemeris_oci deploy/seed/ephemeris_seed_20261206T1015Z.dump* ubuntu@198.51.100.20:~/
```

```bash
# VM
sudo mkdir -p /opt/ephemeris && sudo chown ubuntu: /opt/ephemeris
mkdir -p ~/releases && mv ~/ephemeris-v2026.12.06.tar.gz ~/releases/
tar -xzf ~/releases/ephemeris-v2026.12.06.tar.gz -C /opt/ephemeris
mkdir -p /opt/ephemeris/deploy/seed && mv ~/ephemeris_seed_* /opt/ephemeris/deploy/seed/
cd /opt/ephemeris && (cd deploy/seed && sha256sum -c *.sha256)     # must print "OK"
echo "alias dc='docker compose -f /opt/ephemeris/deploy/docker-compose.prod.yml --env-file /opt/ephemeris/deploy/.env.production'" >> ~/.bashrc
source ~/.bashrc
```

Now do the log-size part of step 6.

## 8. Secrets: `deploy/.env.production`, backup key, object storage

**8a. Backup encryption key (laptop).** The private half never goes to the VM.

```bash
# laptop
age-keygen -o ephemeris-backup-age.key
# prints "Public key: age1..."  <- this goes into the env file as BACKUP_AGE_RECIPIENT
```

Store `ephemeris-backup-age.key` in your password manager **and** in a second safe place. Without it, no backup
can be read.

**8b. The env file (VM).**

```bash
# VM
cd /opt/ephemeris
cp deploy/.env.production.example deploy/.env.production
chmod 600 deploy/.env.production
openssl rand -hex 32         # copy the output -> POSTGRES_PASSWORD
openssl rand -base64 48      # copy the output -> JWT_SECRET
nano deploy/.env.production
```

Fill in the following values, then save with Ctrl-O, Enter, Ctrl-X:
- `DOMAIN=ephemeris.example.org`, your name from step 5.
- `POSTGRES_PASSWORD=` and `JWT_SECRET=` with the two values just generated.
- `BACKUP_AGE_RECIPIENT=age1...` from 8a.
- `EPHEMERIS_VERSION=v2026.12.06`, the tag from step 7.
- Optional: `GEMINI_API_KEY=`. Create it at aistudio.google.com → **Get API key**. Without a key the assistant
  answers only from the offline records.
- Optional: `ALERT_WEBHOOK_URL=`. See MONITORING.md, "ntfy".
- Leave every other value as it is. Scheduler and monitors stay `false` for now, and no Space-Track variable
  is set.

Also copy the finished file into your password manager: it is needed to rebuild the VM.

**8c. Backups to object storage (optional now, recommended before launch).** Oracle's Always Free object storage
gives 20 GB, which it serves through an S3-compatible API.
1. ☰ → **Storage → Buckets** → **Create Bucket** → name `ephemeris-backups`, default settings → **Create**.
2. On the bucket page, note the **Namespace**, and your **region identifier** (e.g. `eu-frankfurt-1`).
3. Top-right profile icon → **My profile** → **Customer secret keys** → **Generate secret key** → name
   `ephemeris-rclone`. Copy the **secret** now (it is shown once) and the **Access key**.
4. On the VM:

```bash
# VM
mkdir -p /opt/ephemeris/deploy/rclone && chmod 700 /opt/ephemeris/deploy/rclone
cat > /opt/ephemeris/deploy/rclone/rclone.conf <<'EOF'
[oci]
type = s3
provider = Other
access_key_id = PASTE_ACCESS_KEY
secret_access_key = PASTE_SECRET
endpoint = https://PASTE_NAMESPACE.compat.objectstorage.PASTE_REGION.oraclecloud.com
region = PASTE_REGION
force_path_style = true
EOF
nano /opt/ephemeris/deploy/rclone/rclone.conf          # replace the four PASTE_ values
chmod 600 /opt/ephemeris/deploy/rclone/rclone.conf
sudo chown -R 10003:10003 /opt/ephemeris/deploy/rclone  # the backup container's user
```

Then set `BACKUP_RCLONE_TARGET=oci:ephemeris-backups` in `deploy/.env.production`.

Finally, prepare the local backup folder:

```bash
# VM
mkdir -p /opt/ephemeris/deploy/backups && sudo chown 10003:10003 /opt/ephemeris/deploy/backups && sudo chmod 700 /opt/ephemeris/deploy/backups
```

## 9. Load the seed and start for the first time (VM)

The order matters. Load the seed into an empty database **before** the first full start.

```bash
# VM
cd /opt/ephemeris
dc build                                   # first build on the VM: 10–20 minutes
dc up -d db                                # only the database
dc ps                                      # db must show "healthy" (wait ~10 s)
SEED=deploy/seed/ephemeris_seed_20261206T1015Z.dump
dc exec -T db pg_restore -U ephemeris -d ephemeris --no-owner --exit-on-error < $SEED
dc run --rm -v /opt/ephemeris/deploy/seed:/seed:ro migrate sh -c \
  "python -m deploy.verify_seed --database-url \"\$DATABASE_URL\" --manifest /seed/$(basename $SEED).manifest.json"
#   must end with "[verify_seed] 32/32 checks passed" (it also brings the schema to the newest migration)
dc up -d                                   # migrate (nothing left to do), api, scheduler, web
dc ps                                      # api "healthy", web "running"; migrate "exited (0)"
curl -fsS https://ephemeris.example.org/api/health
#   {"status":"ok","db":"ok"}  (the first HTTPS request can take ~30 s while Caddy gets the certificate)
```

Open `https://ephemeris.example.org` in a browser: the landing page and the live globe must load.

If you ran `dc up -d` before loading the seed, the database now has an empty schema and the restore fails.
To start again (this deletes only the new, empty database):

```bash
dc stop web api scheduler
dc exec db psql -U ephemeris -d postgres -c "DROP DATABASE ephemeris" -c "CREATE DATABASE ephemeris"
```

Then repeat from `dc exec -T db pg_restore ...`.

If the certificate does not arrive, run `dc logs web | tail -30`. The usual causes are DNS not yet pointing at
the VM, or port 80/443 closed (steps 1 and 4).

## 10a. Smoke test before anyone signs in (laptop)

The scheduler is still off. The public site runs **open access** (`AUTH_MODE=open`, the default with
`ENV=production`; the frontend build defaults to match): no accounts, each browser identified by a random
HttpOnly Secure cookie that owns its saved screens, sweeps, cases and alert marks. Test from the laptop:

```bash
# laptop, in the repository
deploy/smoke_test.sh --base-url https://ephemeris.example.org --expect-scheduler off --open-access
deploy/smoke_test.sh --base-url https://ephemeris.example.org --expect-scheduler off --open-access --allow-writes
```

The second run acts as three separate browsers: it checks the cookie (HttpOnly, Secure, SameSite=Lax), that
sign-in answers 404 and tokens are ignored, that browser B cannot list, read, change, export or delete A's case
or saved sweep (404), that A's alert acknowledgement is personal (B and a fresh browser still see the alert open,
no names shown), and that the shared sweep engine accepts one more and tells the third to "try again in a
minute". It leaves one personal alert mark and one saved sweep owned by a throwaway browser id; no shared row
changes. (With `AUTH_MODE=login` instead: create a `smoke` analyst and use `--allow-writes --user smoke`, as
before.) Migration 015 (`visitor_alert_marks`) must be applied: `deploy.check` refuses open mode without it.

Every line must say PASS. Each run's rate-limit checks block your laptop's IP for about a minute, so wait a
minute between runs. Then, on the VM: `dc exec api python -m deploy.check` (PASS ×4) and
(login mode only) `dc exec api python -m backend.accounts disable smoke`. If anything fails: RUNBOOK 12.

## 10. Create the first analyst (VM)

There is no sign-up page. Accounts are created here.

```bash
# VM
dc exec api python -m backend.accounts create YOURNAME --role admin
#   asks for the password twice (min. 12 characters, not containing the name); nothing is echoed or logged
dc exec api python -m backend.accounts list
```

Log in at `https://ephemeris.example.org/login`. Add other analysts later the same way with `--role analyst`.
Other commands: `reset-password`, `disable`, `enable` and `unlock` (after 5 failed logins).

## 11. Timers: nightly backup and hourly disk check (VM)

```bash
# VM
sudo cp /opt/ephemeris/deploy/systemd/ephemeris-*.service /opt/ephemeris/deploy/systemd/ephemeris-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ephemeris-backup.timer ephemeris-disk-alert.timer
sudo systemctl start ephemeris-backup             # first backup now (~1–2 min)
journalctl -u ephemeris-backup -n 5 --no-pager    # "[backup] done"
ls -lh /opt/ephemeris/deploy/backups/daily
```

Then prove a restore works (laptop key, VM files):

```bash
# laptop
scp -i ~/.ssh/ephemeris_oci ephemeris-backup-age.key ubuntu@198.51.100.20:~/age.key
# VM
chmod 600 ~/age.key && cd /opt/ephemeris && deploy/restore_drill.sh --key ~/age.key && shred -u ~/age.key
#   must end with "[drill] PASS"
```

## 12. Turn on the ingestion scheduler (VM)

The scheduler makes at most one CelesTrak request every 30 minutes. It needs two switches, both off in the seed.

```bash
# VM
sed -i 's/^EPHEMERIS_SCHEDULER_ENABLED=.*/EPHEMERIS_SCHEDULER_ENABLED=true/' deploy/.env.production
dc up -d scheduler                                   # recreated with the new setting
dc exec db psql -U ephemeris -d ephemeris -c "UPDATE ingestion_scheduler SET enabled = true, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
dc exec api python -m pipeline.scheduler --status    # shows both switches on and the next due time
```

After the next :00 or :30, run `dc logs --tail 20 scheduler` and check
`curl -s https://ephemeris.example.org/api/health/status`.

After a day of clean runs, you can turn on the per-launch feeds: set `EPHEMERIS_SCHEDULER_LAUNCHES=true` and run
`dc up -d scheduler`.

What the first 24 hours look like, and when to switch off the laptop's fetching: RUNBOOK 10 and 11.

## 13. External uptime check

First, from the laptop, run the smoke test against the live site (deploy/rehearsal.md, "Smoke test against any
URL"): `deploy/smoke_test.sh --base-url https://<domain> --expect-scheduler off`, then the same with
`--allow-writes --user <analyst>`. Every line must say PASS.

Set up the two free UptimeRobot monitors in [MONITORING.md](internal/MONITORING.md) (health + `ephemeris OK` keyword).

## 14. Later: turn on the alert monitors (VM)

Only after the scheduler has run cleanly for a while. The monitors only read and write the database; they make
no network requests.

```bash
# VM
sed -i 's/^EPHEMERIS_MONITORS_ENABLED=.*/EPHEMERIS_MONITORS_ENABLED=true/' deploy/.env.production
dc exec db psql -U ephemeris -d ephemeris -c "UPDATE monitor_control SET enabled = true, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
dc --profile monitors up -d monitors
dc logs --tail 20 monitors                           # one run at each :00 / :30
```

To turn them off again, use either switch: `UPDATE monitor_control SET enabled = false ...`, or
`dc --profile monitors stop monitors`.

---

Done. Go through [LAUNCH_CHECKLIST.md](internal/LAUNCH_CHECKLIST.md) before you tell anyone the address.
