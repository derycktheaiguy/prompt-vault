# Backup and Tested Restore Procedure (`docs/restore.md`)

Prompt Vault performs automatic nightly encrypted backups via the `worker` container and also supports manual `pg_dump` snapshots.

## 1. Automated Encrypted Backups (`AES-256-GCM`)

The worker service writes encrypted full-fidelity JSON backups to the `backups_vol` Docker volume (`/backups/prompt_vault_backup_YYYYMMDD_HHMMSS.enc`) and retains them for 14 days (`BACKUP_RETENTION_DAYS=14`).

### How to Restore an Encrypted `.enc` Backup

1. Ensure your `./secrets/master.key` matches the master key that encrypted the backup.
2. Run the one-line decrypt-and-restore command inside the `api` container:
   ```bash
   docker compose exec api python -c "
   from pathlib import Path
   from app.security import decrypt_secret
   enc = Path('/backups/prompt_vault_backup_LATEST.enc').read_text().strip()
   Path('/tmp/restored.json').write_text(decrypt_secret(enc))
   print('Decrypted to /tmp/restored.json')
   "
   ```
3. Import `/tmp/restored.json` through the web UI **Import** button or via the CLI:
   ```bash
   vault add --file /tmp/restored.json
   ```

## 2. Full PostgreSQL Database Dump & Restore (`pg_dump`)

### Create a PostgreSQL Backup
```bash
docker compose exec -T db pg_dump -U promptvault -d promptvault -Fc > promptvault_db.dump
```

### Restore onto a Fresh Install
1. Bring up the database container on the fresh machine:
   ```bash
   docker compose up -d db
   ```
2. Restore the dump:
   ```bash
   docker compose exec -T db pg_restore -U promptvault -d promptvault --clean --if-exists < promptvault_db.dump
   ```
3. Start the remaining services:
   ```bash
   docker compose up -d
   ```
