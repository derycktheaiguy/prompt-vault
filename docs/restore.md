# Backups and Restore

Prompt Vault backs up the whole PostgreSQL database every night, encrypted with AES-256-GCM under your master key. CI restores a real backup into PostgreSQL 16 on every push (`test_postgres_backup_and_restore_round_trip` in `api/tests/test_production.py`), so this procedure is tested, not just written down.

## How nightly backups work

- The `worker` container queues one backup per UTC day once the clock passes `BACKUP_HOUR_UTC` (default `3`, so 03:00 UTC). If the worker was down at that hour, the backup runs as soon as it comes back that day. A failed backup is retried up to three times.
- Each backup is a full `pg_dump --format=custom` of the database: users, prompts, versions, providers (keys stay encrypted), settings and the audit log.
- Files are written to the `backups_vol` volume as `/backups/prompt_vault_backup_YYYYMMDD_HHMMSS.pgdump.enc`, readable only by the app user (mode `0600`).
- Files older than `BACKUP_RETENTION_DAYS` (default `14`) are deleted after each new backup.

**Keep a copy of `secrets/master.key` somewhere safe and separate from the backups.** Without it, no backup can be decrypted.

## List backups or take one now

```bash
docker compose exec worker python -m app.backup list
```

```bash
docker compose exec worker python -m app.backup create
```

## Copy backups off the machine

The volume lives on the same disk as the database. Copy backups somewhere else on a schedule:

```bash
docker compose cp worker:/backups ./vault-backups
```

## Restore a backup

A restore replaces every table in the database with the backup's contents. It runs in one transaction, so if anything fails the database is left as it was.

1. Make sure `./secrets/master.key` is the key that was in use when the backup was made.
2. Stop the services that write to the database:
   ```bash
   docker compose stop api worker
   ```
3. Restore. Replace the file name with the one you want, from `python -m app.backup list`:
   ```bash
   docker compose run --rm --no-deps api python -m app.backup restore /backups/prompt_vault_backup_20261120_030000.pgdump.enc --yes
   ```
4. Start everything again. The api applies any newer schema migrations at startup, so restoring an older backup into a newer Prompt Vault version is safe:
   ```bash
   docker compose up -d
   ```

### Restoring onto a new machine

1. Install Prompt Vault, copy your old `secrets/master.key` into `./secrets/` (then `chmod 640 secrets/master.key`), and copy `.env`. Check that `SECRETS_GID` in `.env` matches `id -g` on the new machine.
2. Start only the database: `docker compose up -d db`.
3. Copy the backup file into the volume: `docker compose run --rm --no-deps -v "$PWD/vault-backups:/import:ro" api cp /import/<file>.enc /backups/`.
4. Follow steps 3 and 4 above.

## Local development (SQLite)

Without PostgreSQL, the worker writes an encrypted JSON export of the prompt library instead (`*.json.enc`). Restoring one decrypts it to a file you import through the web UI **Import** button:

```bash
python -m app.backup restore /path/to/prompt_vault_backup_<ts>.json.enc --json-output ./restored.json
```

## Schema migrations

Database changes ship as Alembic migrations in `api/migrations/versions/`. The api runs `python -m app.migrations upgrade` logic at startup, so upgrades need no manual step. A database created by a build from before migrations existed is detected and adopted automatically, with no data changes. To check the current revision by hand:

```bash
docker compose exec api python -m app.migrations current
```
