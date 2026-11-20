FROM node:22.23.5-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

RUN apk add --no-cache libcap && setcap -r /usr/bin/caddy
RUN adduser -D -u 10001 vaultweb
ENV XDG_DATA_HOME=/tmp \
    XDG_CONFIG_HOME=/tmp
COPY --from=builder /app/dist /srv
COPY Caddyfile.web /etc/caddy/Caddyfile

USER 10001:10001
EXPOSE 8080
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
