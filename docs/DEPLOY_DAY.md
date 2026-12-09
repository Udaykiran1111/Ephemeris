# Deploy day: copy-paste sheet (Windows laptop → Oracle Cloud Always Free)

A first-time walk-through of [DEPLOY_ORACLE.md](DEPLOY_ORACLE.md), in order, for a Windows laptop. Each block says
where it runs: **PowerShell** (laptop), **Git Bash** (laptop, in the repository folder), **Oracle console**
(browser) or **VM** (after `ssh`). Steps marked **[OWNER]** need your accounts, payment card, or secrets; nobody
else can do them. Replace `203.0.113.7` with your laptop's public IP and `198.51.100.20` with the VM's reserved IP
everywhere.

Time: about 2–3 hours, most of it waiting (VM build 10–20 min, seed copy, certificate).

---

## A. Before you start (laptop)

1. **[OWNER]** Oracle Cloud account at cloud.oracle.com (card needed for identity; Always Free is not charged).
   The **home region** is chosen at sign-up and **cannot be changed**; Always Free Arm VMs exist only there.
   Pick the region nearest your users that you can get, e.g. `India South (Hyderabad)` or `India West (Mumbai)`.
2. Tests, build and perf budget pass on the commit you deploy (Git Bash):
   ```bash
   ENABLE_BACKGROUND_JOBS=false venv/Scripts/python.exe -m unittest discover -s tests -t .
   (cd frontend && npm run build)
   ```
3. Docker Desktop is running with the `ephemeris1-db` container, and C: has about 3 GB free.
4. Install `age` for the backup key (PowerShell): `winget install FiloSottile.age` (open a new window after).

## B. Network (Oracle console) [OWNER]

5. Your public IP: open https://ifconfig.me, note it (e.g. `203.0.113.7`).
6. ☰ → **Networking → Virtual cloud networks** → check the region (top right) is your home region →
   **Start VCN Wizard** → **Create VCN with Internet Connectivity** → name `ephemeris-vcn`, default CIDRs →
   **Next** → **Create**.
7. Open `ephemeris-vcn` → **Security Lists** → **Default Security List** → **Ingress Rules**:
   - **Delete** the rule `0.0.0.0/0  TCP  22`.
   - **Add Ingress Rules** (Source Type CIDR, stateless unchecked), three rules:

     | Source CIDR | Protocol | Destination port |
     |---|---|---|
     | `203.0.113.7/32` | TCP | `22` |
     | `0.0.0.0/0` | TCP | `80` |
     | `0.0.0.0/0` | TCP | `443` |

   - Keep the two ICMP rules. Add nothing else (the database is never exposed).

## C. SSH key (PowerShell)

8. ```powershell
   ssh-keygen -t ed25519 -f $env:USERPROFILE\.ssh\ephemeris_oci -C ephemeris-vm
   # Enter a passphrase (recommended) or press Enter twice
   Get-Content $env:USERPROFILE\.ssh\ephemeris_oci.pub      # the ONE line to paste into Oracle
   ```
   Never share the file without `.pub` (the private key).

## D. Create the VM (Oracle console) [OWNER]

9. ☰ → **Compute → Instances** → **Create instance**, name `ephemeris`.
10. **Image and shape → Edit**:
    - **Change image** → **Ubuntu** → **Canonical Ubuntu 24.04** (aarch64 is chosen for Ampere) → **Select image**.
    - **Change shape** → **Virtual machine** → **Ampere** → **VM.Standard.A1.Flex**, **OCPUs 2**, **Memory 12 GB**
      → **Select shape**. The "Always Free-eligible" label must show.
11. **Networking**: `ephemeris-vcn`, its **public subnet**, **Automatically assign public IPv4 address** on.
12. **Add SSH keys** → **Paste public keys** → the line from step 8.
13. **Boot volume** → **Specify a custom boot volume size** → `100` GB (inside the free 200 GB).
14. **Create**. Wait for **Running** (1–3 min).
    - **"Out of host capacity" / "Out of capacity for shape"**: common and not your fault. In order: pick another
      **Availability domain** under Placement and retry; retry at another time of day (early morning UTC works
      more often); create it with **1 OCPU / 6 GB** now and raise it later (Instance → **Edit** → **Shape**);
      upgrading the account to Pay As You Go (step 17) also gives priority. Do not pick a non-free shape.
15. **Reserved public IP**: instance page → **Attached VNICs** → the VNIC → **IPv4 Addresses** → **⋮ → Edit** →
    **Reserved public IP** → **Create new reserved IP** (`ephemeris-ip`) → **Update**. Note it, e.g.
    `198.51.100.20`.
16. **Instance metadata v2 only**: instance page → **Instance information** → **Instance metadata service** →
    **Edit** → **Version 2 only** → **Save changes** (no restart). (Or **More actions → Edit → Show advanced
    options**.)
17. **Budget alert** (and, your choice, Pay As You Go to avoid idle reclamation; free limits still cost $0):
    ☰ → **Billing & Cost Management → Budgets** → **Create Budget** → monthly, `$1`, alert at 100 % to your e-mail.
    Pay As You Go: ☰ → **Billing → Upgrade and manage payment**.

## E. First login and VM setup

18. (PowerShell) `ssh -i $env:USERPROFILE\.ssh\ephemeris_oci ubuntu@198.51.100.20` → answer `yes`.
19. (VM) metadata check, firewall, updates:
    ```bash
    curl -s -o /dev/null -w "v1 %{http_code}\n" http://169.254.169.254/opc/v1/instance/
    curl -s -o /dev/null -w "v2 %{http_code}\n" -H "Authorization: Bearer Oracle" http://169.254.169.254/opc/v2/instance/
    #   expect: v1 404   v2 200
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
    sudo iptables -I INPUT 6 -m state --state NEW -p udp --dport 443 -j ACCEPT
    sudo netfilter-persistent save
    sudo apt-get update && sudo apt-get -y upgrade && sudo reboot
    ```
20. (VM, after ssh again) Docker:
    ```bash
    sudo apt-get install -y ca-certificates curl
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list
    sudo apt-get update
    sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    sudo usermod -aG docker ubuntu
    exit
    ```
    ssh in again, then `docker run --rm hello-world` → "Hello from Docker!".

## F. Host name (no domain needed)

21. Use **sslip.io** from the reserved IP: `198.51.100.20` → **`198-51-100-20.sslip.io`** (dashes, nothing to
    register). Check (PowerShell): `nslookup 198-51-100-20.sslip.io` shows `198.51.100.20`.
    If Caddy later logs "too many certificates" or "rateLimited", switch to DuckDNS (DEPLOY_ORACLE step 5).

## G. Seed and release (laptop, Git Bash, in the repository)

22. Build the seed **today** (reads the live DB with `pg_dump` only; builds and drops a temporary database):
    ```bash
    deploy/make_seed.sh --from-db ephemeris
    SEED=$(ls -t deploy/seed/*.dump | head -1); echo $SEED
    deploy/verify_seed.sh $SEED
    #   every line PASS, ending "[verify_seed] 32/32 checks passed": CelesTrak rows only (no Space-Track),
    #   no users, no account names on alerts, no cases/audit/plan rows, counts = manifest. Stop on any FAIL.
    ```
23. Tag and pack the code, copy code + seed to the VM:
    ```bash
    TAG=v$(date -u +%Y.%m.%d)
    git tag $TAG && git archive --format=tar.gz -o ephemeris-$TAG.tar.gz $TAG
    scp -i ~/.ssh/ephemeris_oci ephemeris-$TAG.tar.gz ubuntu@198.51.100.20:~/
    scp -i ~/.ssh/ephemeris_oci $SEED $SEED.sha256 $SEED.manifest.json ubuntu@198.51.100.20:~/
    echo $TAG $SEED                                    # note both for steps 25 and 28
    ```
    (Git Bash's `~/.ssh` is the same folder as PowerShell's `$env:USERPROFILE\.ssh`.)
24. (VM) unpack and check the seed:
    ```bash
    TAG=v2026.12.15                                      # the tag from step 23
    sudo mkdir -p /opt/ephemeris && sudo chown ubuntu: /opt/ephemeris
    mkdir -p ~/releases && mv ~/ephemeris-$TAG.tar.gz ~/releases/
    tar -xzf ~/releases/ephemeris-$TAG.tar.gz -C /opt/ephemeris
    mkdir -p /opt/ephemeris/deploy/seed && mv ~/ephemeris_seed_* /opt/ephemeris/deploy/seed/
    cd /opt/ephemeris && (cd deploy/seed && sha256sum -c *.sha256)          # must print "OK"
    echo "alias dc='docker compose -f /opt/ephemeris/deploy/docker-compose.prod.yml --env-file /opt/ephemeris/deploy/.env.production'" >> ~/.bashrc
    source ~/.bashrc
    sudo cp deploy/docker-daemon.json /etc/docker/daemon.json
    sudo mkdir -p /etc/systemd/journald.conf.d && sudo cp deploy/journald-ephemeris.conf /etc/systemd/journald.conf.d/ephemeris.conf
    sudo systemctl restart docker systemd-journald
    ```

## H. Secrets [OWNER]

25. Backup key (PowerShell, laptop; the private half never goes to the VM):
    ```powershell
    age-keygen -o ephemeris-backup-age.key        # prints "Public key: age1..."
    ```
    Save `ephemeris-backup-age.key` in your password manager **and** a second safe place.
26. (VM) env file and generated secrets:
    ```bash
    cd /opt/ephemeris
    cp deploy/.env.production.example deploy/.env.production && chmod 600 deploy/.env.production
    openssl rand -hex 32        # -> POSTGRES_PASSWORD
    openssl rand -base64 48     # -> JWT_SECRET
    nano deploy/.env.production # Ctrl-O, Enter, Ctrl-X to save
    ```
    Fill in exactly these; leave every other line as it is:

    | Key | Value |
    |---|---|
    | `DOMAIN` | `198-51-100-20.sslip.io` (no `https://`, no slash) |
    | `EPHEMERIS_VERSION` | the tag, e.g. `v2026.12.15` |
    | `POSTGRES_PASSWORD` | the `openssl rand -hex 32` output |
    | `JWT_SECRET` | the `openssl rand -base64 48` output |
    | `BACKUP_AGE_RECIPIENT` | the `age1...` public key from step 25 |
    | `AUTH_MODE` | keep `open` (public, no accounts); `COOKIE_SECURE=true` stays |
    | `GEMINI_API_KEY` | optional (aistudio.google.com → **Get API key**). Without it the Data & AI assistant answers only from the offline records. |
    | `NASA_API_KEY` | optional (api.nasa.gov). Without it the landing picture uses NASA's shared `DEMO_KEY` limit and may be missing at busy times. `ENABLE_PUBLIC_UPSTREAM=false` makes no outside requests at all (no picture, no news). |
    | `ALERT_WEBHOOK_URL` | optional (MONITORING.md, "ntfy") |
    | `EPHEMERIS_OWNER_USER_ID`, Space-Track | leave empty / unset (not allowed on the public VM) |
    | `EPHEMERIS_SCHEDULER_ENABLED`, `EPHEMERIS_MONITORS_ENABLED` | keep `false` for now |

    Copy the finished file into your password manager (needed to rebuild the VM).
27. (VM) backup folder (object storage is optional; DEPLOY_ORACLE 8c):
    ```bash
    mkdir -p /opt/ephemeris/deploy/backups && sudo chown 10003:10003 /opt/ephemeris/deploy/backups && sudo chmod 700 /opt/ephemeris/deploy/backups
    ```

## I. Seed, migrations, first start (VM)

28. Load the seed into the empty database **before** the first full start:
    ```bash
    cd /opt/ephemeris
    dc build                                         # 10-20 min the first time
    dc up -d db && sleep 10 && dc ps                 # db "healthy"
    SEED=deploy/seed/ephemeris_seed_20261215T0800Z.dump    # the file from step 22
    dc exec -T db pg_restore -U ephemeris -d ephemeris --no-owner --exit-on-error < $SEED
    dc run --rm migrate python -m deploy.migrate status     # seed is at 012: 013, 014, 015 pending
    dc run --rm -v /opt/ephemeris/deploy/seed:/seed:ro migrate sh -c \
      "python -m deploy.verify_seed --database-url \"\$DATABASE_URL\" --manifest /seed/$(basename $SEED).manifest.json"
    #   checks the seed is at 012, runs "deploy.migrate up" (013, 014, 015 visitor_alert_marks), then checks
    #   the rest; ends "[verify_seed] 32/32 checks passed". Run it BEFORE any other "migrate up".
    dc run --rm migrate python -m deploy.migrate up         # "up to date" (does nothing)
    dc run --rm migrate python -m deploy.migrate status     # nothing pending; 015 listed as applied
    ```
    Open mode needs 015: `deploy.check` refuses `AUTH_MODE=open` without it.
29. Start everything and check:
    ```bash
    dc up -d
    dc ps                                            # api "healthy", web "running", migrate "exited (0)"
    curl -fsS https://198-51-100-20.sslip.io/api/health     # {"status":"ok","db":"ok"}; first call ~30 s (certificate)
    dc exec api python -m deploy.check               # PASS x4
    ```
    Open `https://198-51-100-20.sslip.io` in a browser: landing page, then **Open the workspace**: no sign-in,
    five tabs, "This browser only" top right.
    - If you ran `dc up -d` before loading the seed: `dc stop web api scheduler`, then
      `dc exec db psql -U ephemeris -d postgres -c "DROP DATABASE ephemeris" -c "CREATE DATABASE ephemeris"`,
      and repeat step 28 from `pg_restore`.
    - No certificate: `dc logs web | tail -30` (DNS name wrong, or ports 80/443 closed in steps 7 or 19).

## J. Smoke test (laptop, Git Bash, in the repository)

30. ```bash
    deploy/smoke_test.sh --base-url https://198-51-100-20.sslip.io --expect-scheduler off --open-access
    # wait one minute (its rate-limit checks block your IP briefly), then:
    deploy/smoke_test.sh --base-url https://198-51-100-20.sslip.io --expect-scheduler off --open-access --allow-writes
    ```
    Every line must say PASS. Any FAIL: stop, RUNBOOK 12; do not announce the address.

## K. Timers, scheduler, uptime (VM / browser)

31. (VM) nightly backup and disk check:
    ```bash
    sudo cp /opt/ephemeris/deploy/systemd/ephemeris-*.service /opt/ephemeris/deploy/systemd/ephemeris-*.timer /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now ephemeris-backup.timer ephemeris-disk-alert.timer
    sudo systemctl start ephemeris-backup && journalctl -u ephemeris-backup -n 5 --no-pager    # "[backup] done"
    ```
    Restore drill **[OWNER]** (needs the private key for a moment): PowerShell
    `scp -i $env:USERPROFILE\.ssh\ephemeris_oci ephemeris-backup-age.key ubuntu@198.51.100.20:~/age.key`, then VM
    `chmod 600 ~/age.key && cd /opt/ephemeris && deploy/restore_drill.sh --key ~/age.key && shred -u ~/age.key`
    → "[drill] PASS".
32. (VM) ingestion scheduler on (one CelesTrak request per 30 min at most):
    ```bash
    sed -i 's/^EPHEMERIS_SCHEDULER_ENABLED=.*/EPHEMERIS_SCHEDULER_ENABLED=true/' deploy/.env.production
    dc up -d scheduler
    dc exec db psql -U ephemeris -d ephemeris -c "UPDATE ingestion_scheduler SET enabled = true, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
    dc exec api python -m pipeline.scheduler --status
    ```
33. **[OWNER]** After the VM's first successful `active` fetch (`dc logs --tail 20 scheduler`), turn off the
    laptop's fetching so only one machine fetches: Task Scheduler → `Ephemeris\IngestionTick` → **Disable**
    (RUNBOOK 11).
34. **[OWNER]** UptimeRobot: two free monitors (MONITORING.md): `https://198-51-100-20.sslip.io/api/health` and
    the `ephemeris OK` keyword check. Then go through LAUNCH_CHECKLIST.md and announce the address.

## L. First 24 hours (VM)

35. Check a few times during the day:
    ```bash
    dc ps                                              # all healthy / running
    dc exec api python -m pipeline.scheduler --status  # next due times; no halt
    dc logs --since 24h scheduler | tail -40           # ~13 requests in 24 h; "not updated" 403 is normal
    curl -s https://198-51-100-20.sslip.io/api/health/status
    df -h /                                            # under 80 %
    ls -lh /opt/ephemeris/deploy/backups/daily         # one backup per night
    ```
    Expect: ingestion moves from `STALE` to `OK` after the first `active` fetch. Alert monitors stay off (the
    Alerts tab shows historical alerts with the "monitors inactive" banner) until DEPLOY_ORACLE step 14.
    A 429 or unexpected 403 halts the scheduler: RUNBOOK 7.

## M. Roll back

36. Code (VM), to the previous release:
    ```bash
    cd /opt/ephemeris
    tar -xzf ~/releases/ephemeris-<previous>.tar.gz -C /opt/ephemeris
    sed -i 's/^EPHEMERIS_VERSION=.*/EPHEMERIS_VERSION=<previous>/' deploy/.env.production
    dc up -d
    ```
    If the bad release applied a migration, restore the backup taken just before it (RUNBOOK 2).
37. First deployment going wrong (nothing announced yet): take the site down with `dc stop web` (the laptop keeps
    running as before, nothing else changes), fix, then `dc up -d web`. To start over completely, terminate the
    instance in the console; keep the reserved IP so the host name stays the same.

## Who does what

| Only you **[OWNER]** | Anyone with this sheet |
|---|---|
| Oracle account, region, payment card, budget/upgrade choice | steps 2–3, 18–24, 28–32, 35–37 on the laptop/VM once you give access |
| VCN, VM, reserved IP, metadata setting (console) | |
| Backup key, env-file secrets, API keys, password-manager copies | |
| Disabling the laptop task, UptimeRobot, the announcement | |
