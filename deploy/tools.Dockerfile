# syntax=docker/dockerfile:1.7
# Backup / restore tools: pg_dump 16 (matches the server), age (encryption), rclone (object storage). Multi-arch.
# Used by the compose `backup` / `restore` services and by deploy/restore_drill.sh; the VM needs only Docker.
FROM alpine:3.20
RUN apk add --no-cache bash coreutils curl postgresql16-client age rclone tzdata \
 && addgroup -S -g 10003 ops && adduser -S -D -H -u 10003 -G ops ops
COPY --chmod=0755 deploy/backup.sh deploy/restore.sh /usr/local/bin/
USER 10003:10003
WORKDIR /backups
ENTRYPOINT ["/bin/bash"]
