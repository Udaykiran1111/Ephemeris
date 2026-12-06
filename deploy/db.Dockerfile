# PostgreSQL 16 + PostGIS for linux/arm64 and amd64.
# postgis/postgis:16-3.4 (the laptop image) is published for amd64 only, so the VM builds this instead: the official
# multi-arch postgres:16 image plus the PGDG PostGIS 3 package. Ephemeris stores no geometry (live: 0 geometry columns
# outside the extension's own empty `tiger` tables); PostGIS is installed only because db/schema.sql creates it.
# The server process runs as the image's `postgres` user (the entrypoint drops root).
FROM postgres:16-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-16-postgis-3 \
 && rm -rf /var/lib/apt/lists/*
