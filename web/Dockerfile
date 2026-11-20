FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json ./
RUN npm install

COPY . .
RUN npm run build

FROM caddy:2.8-alpine

RUN apk add --no-cache libcap && setcap -r /usr/bin/caddy
RUN adduser -D -u 10001 vaultweb
ENV XDG_DATA_HOME=/tmp \
    XDG_CONFIG_HOME=/tmp
COPY --from=builder /app/dist /srv
COPY Caddyfile.web /etc/caddy/Caddyfile

USER 10001:10001
EXPOSE 8080
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
