# syntax=docker/dockerfile:1.7
# Built frontend + Caddy (automatic HTTPS for $DOMAIN, reverse proxy for /api). Multi-arch.
# The frontend is built once on the build machine's own platform (static files are architecture-independent).
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# VITE_API_URL stays unset: the app calls the relative path /api, which Caddy forwards to the API.
RUN npm run build

FROM caddy:2-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/dist /srv
# Non-root: the caddy binary carries cap_net_bind_service, so ports 80/443 still bind.
RUN addgroup -S -g 10002 web && adduser -S -D -H -u 10002 -G web web \
 && mkdir -p /data /config && chown -R web:web /data /config
USER 10002:10002
