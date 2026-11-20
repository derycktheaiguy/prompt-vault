FROM python:3.12.16-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 1. Apply Debian security updates. The base image is pinned by digest, so
#    without this, already-fixed CVEs stay in the image (and fail the Trivy
#    scan in CI) until the digest is bumped.
# 2. pg_dump must match the server's major version (pgvector pg16 in
#    docker-compose.yml), so install postgresql-client-16 from the official
#    PostgreSQL apt repository instead of Debian's default client.
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && . /etc/os-release \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/keyrings/pgdg.asc \
    && echo "deb [signed-by=/usr/share/keyrings/pgdg.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-16 \
    && apt-get purge -y curl && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -g 10001 vaultuser && \
    useradd -u 10001 -g vaultuser -s /bin/sh -m vaultuser

# Named volumes copy the ownership of their mount point the first time they are
# mounted, so these must exist and belong to the app user before the volumes do.
RUN mkdir -p /backups /exports && chown 10001:10001 /backups /exports && chmod 700 /backups

WORKDIR /app

COPY requirements.txt .
# requirements.txt is a fully pinned lock file with hashes (see requirements.in).
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY --chown=vaultuser:vaultuser . .

USER 10001:10001

EXPOSE 8000

# The api is reachable only from the internal Docker network through Caddy, which
# sets X-Forwarded-For itself, so trusting proxy headers here gives the real client
# IP for login rate limits and the audit log.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
