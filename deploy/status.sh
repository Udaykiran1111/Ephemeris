#!/usr/bin/env bash
# Owner's one-screen status on the VM: containers, the app's status line, disk, last backup, cert expiry.
#   deploy/status.sh
cd "$(dirname "$0")/.."
DC="docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production"
DOMAIN=$(grep -E '^DOMAIN=' deploy/.env.production | cut -d= -f2-)
$DC ps --format 'table {{.Service}}\t{{.Status}}'
echo
curl -fsS -m 10 "https://$DOMAIN/api/health/status" || echo "status line: UNREACHABLE (https://$DOMAIN/api/health/status)"
df -h / | awk 'NR==2 {print "disk /: " $5 " used, " $4 " free"}'
ls -1t deploy/backups/daily/*.age 2>/dev/null | head -1 | xargs -r -n1 basename | sed 's/^/last backup: /'
echo | openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null \
  | sed 's/notAfter=/certificate valid until: /'
