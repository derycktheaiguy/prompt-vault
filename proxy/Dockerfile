# Caddy is rebuilt from source so its Go dependencies can be patched ahead of an
# upstream release. Caddy 2.11.9 ships golang.org/x/net v0.60.0, which has
# CVE-2026-78661 (fixed in v0.62.0). Drop the --replace once a Caddy release
# includes the fix, and keep this file and web/Dockerfile in step.
FROM caddy:2.11.9-builder-alpine@sha256:646fee578e680989ca5c7fd1ce6f1de574d19fd71ef2221810cc0510a9f40c86 AS caddy-build
RUN XCADDY_SETCAP=0 xcaddy build v2.11.9 \
    --replace golang.org/x/net=golang.org/x/net@v0.62.0 \
    --output /usr/bin/caddy

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

# The rebuilt binary carries no file capabilities. Caddy listens on 8080/8443
# inside the container (see Caddyfile), so it needs no Linux capabilities and
# runs as an unprivileged user. apk upgrade applies Alpine security fixes that
# landed after the pinned base image.
COPY --from=caddy-build /usr/bin/caddy /usr/bin/caddy
RUN apk upgrade --no-cache \
    && adduser -D -H -u 10001 vaultproxy \
    && mkdir -p /data /config \
    && chown -R 10001:10001 /data /config

COPY Caddyfile /etc/caddy/Caddyfile

USER 10001:10001
EXPOSE 8080 8443
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
