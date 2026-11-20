FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

# Run Caddy as an unprivileged user. It listens on 8080/8443 inside the container
# (see Caddyfile), so it needs no Linux capabilities: drop the image's file
# capability on the binary, which no-new-privileges would block anyway.
RUN apk add --no-cache libcap \
    && setcap -r /usr/bin/caddy \
    && apk del libcap \
    && adduser -D -H -u 10001 vaultproxy \
    && mkdir -p /data /config \
    && chown -R 10001:10001 /data /config

COPY Caddyfile /etc/caddy/Caddyfile

USER 10001:10001
EXPOSE 8080 8443
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
