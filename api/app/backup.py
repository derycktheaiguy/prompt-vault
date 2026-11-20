"""Encrypted nightly backups and restore for Prompt Vault.

PostgreSQL (production): `pg_dump --format=custom` of the whole database,
encrypted with AES-256-GCM under the master key. Restores go through
`pg_restore --clean --if-exists --single-transaction`.

SQLite (local development only): a JSON export of the prompt library,
encrypted the same way. It is restored through the Import screen.

Encrypted file layout: MAGIC + kind byte + AES-GCM(nonce + ciphertext + tag).
The magic and kind are bound to the ciphertext as associated data, so a file
cannot be relabeled as the other kind without failing decryption.

The worker schedules one backup per UTC day at or after BACKUP_HOUR_UTC.
Operators can also run:
    python -m app.backup create
    python -m app.backup list
    python -m app.backup restore /backups/<file>.enc --yes
"""
import argparse
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import settings
from app.models import BackgroundJob
from app.security import decrypt_bytes, decrypt_secret, encrypt_bytes

logger = logging.getLogger("prompt_vault.backup")

MAGIC = b"PVBK1"
KIND_PG_DUMP = b"P"
KIND_JSON_EXPORT = b"J"
FILE_PREFIX = "prompt_vault_backup_"
PG_TIMEOUT_SECONDS = 1800


@dataclass(frozen=True)
class DecodedBackup:
    kind: bytes
    data: bytes


def is_postgres() -> bool:
    return make_url(settings.database_url).get_backend_name() == "postgresql"


def _pg_env_and_db() -> tuple[dict[str, str], str]:
    """Builds libpq environment variables from DATABASE_URL.

    The password goes in PGPASSWORD, never on the command line, so it does not
    show up in process listings.
    """
    url = make_url(settings.database_url)
    env = dict(os.environ)
    if url.host:
        env["PGHOST"] = url.host
    if url.port:
        env["PGPORT"] = str(url.port)
    if url.username:
        env["PGUSER"] = url.username
    if url.password:
        env["PGPASSWORD"] = url.password
    sslmode = url.query.get("sslmode")
    if isinstance(sslmode, str):
        env["PGSSLMODE"] = sslmode
    if not url.database:
        raise RuntimeError("DATABASE_URL has no database name.")
    return env, url.database


def _require_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(
            f"`{name}` is not installed. The api image installs postgresql-client-16; "
            "install a client that matches the server's major version."
        )
    return path


def encode_backup(kind: bytes, data: bytes) -> bytes:
    header = MAGIC + kind
    return header + encrypt_bytes(data, associated_data=header)


def decode_backup(blob: bytes) -> DecodedBackup:
    if blob.startswith(MAGIC):
        header = blob[: len(MAGIC) + 1]
        kind = header[len(MAGIC):]
        if kind not in (KIND_PG_DUMP, KIND_JSON_EXPORT):
            raise ValueError("Unknown backup kind in file header.")
        return DecodedBackup(kind=kind, data=decrypt_bytes(blob[len(header):], associated_data=header))
    # Earlier builds wrote base64 text produced by encrypt_secret (JSON export).
    text = decrypt_secret(blob.decode("utf-8").strip())
    return DecodedBackup(kind=KIND_JSON_EXPORT, data=text.encode("utf-8"))


def _dump_postgres() -> bytes:
    pg_dump = _require_binary("pg_dump")
    env, dbname = _pg_env_and_db()
    result = subprocess.run(
        [pg_dump, "--format=custom", "--no-password", "--dbname", dbname],
        env=env,
        capture_output=True,
        timeout=PG_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    if not result.stdout:
        raise RuntimeError("pg_dump produced no output.")
    return result.stdout


def _export_json(db: Session) -> bytes:
    from app.services.export import generate_export_payload

    raw_bytes, _, _ = generate_export_payload(
        db=db,
        user_id="system",
        selection={"mode": "all"},
        export_format="json",
        options={
            "include_versions": True,
            "include_variables": True,
            "include_presets": True,
            "include_ratings": True,
            "scrubber_action": "keep",
        },
    )
    return raw_bytes


def prune_old_backups(backup_dir: Path, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=settings.backup_retention_days)).timestamp()
    removed = 0
    for f in backup_dir.glob(f"{FILE_PREFIX}*.enc"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
            removed += 1
    return removed


def create_backup(db: Session) -> Path:
    """Writes one encrypted backup file and prunes files past the retention window."""
    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    if is_postgres():
        kind, data, suffix = KIND_PG_DUMP, _dump_postgres(), "pgdump"
    else:
        kind, data, suffix = KIND_JSON_EXPORT, _export_json(db), "json"

    out_file = backup_dir / f"{FILE_PREFIX}{ts}.{suffix}.enc"
    tmp_file = out_file.with_suffix(out_file.suffix + ".partial")
    fd = os.open(tmp_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(encode_backup(kind, data))
    tmp_file.replace(out_file)

    pruned = prune_old_backups(backup_dir)
    logger.info("Wrote backup %s (%d bytes). Pruned %d old backups.", out_file.name, out_file.stat().st_size, pruned)
    return out_file


def restore_backup(path: Path, json_output: Path | None = None) -> str:
    """Restores a backup file.

    PostgreSQL dumps are restored into DATABASE_URL in one transaction. Stop the
    api and worker first so nothing writes during the restore. JSON exports are
    decrypted to `json_output` for import through the web UI or CLI.
    """
    decoded = decode_backup(path.read_bytes())

    if decoded.kind == KIND_JSON_EXPORT:
        target = json_output or Path("/tmp/restored.json")
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(decoded.data)
        return f"Decrypted JSON export to {target}. Import it with the web UI Import button."

    if not is_postgres():
        raise RuntimeError("This is a PostgreSQL backup, but DATABASE_URL is not a PostgreSQL database.")
    pg_restore = _require_binary("pg_restore")
    env, dbname = _pg_env_and_db()
    result = subprocess.run(
        [
            pg_restore,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--single-transaction",
            "--exit-on-error",
            "--no-password",
            "--dbname",
            dbname,
        ],
        input=decoded.data,
        env=env,
        capture_output=True,
        timeout=PG_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"pg_restore failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    return f"Restored PostgreSQL backup {path.name} into database '{dbname}'."


def list_backups() -> list[Path]:
    backup_dir = Path(settings.backup_dir)
    if not backup_dir.exists():
        return []
    return sorted(backup_dir.glob(f"{FILE_PREFIX}*.enc"))


def schedule_nightly_backup(db: Session, now: datetime | None = None) -> BackgroundJob | None:
    """Queues today's backup job once the configured UTC hour has passed.

    One job per UTC day. If the worker was down at the scheduled hour, the job is
    queued as soon as it comes back that day. A failed job does not block the next
    day's backup, and the worker retries a failed job up to three times.
    """
    now = now or datetime.now(timezone.utc)
    if now.hour < settings.backup_hour_utc:
        return None
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    existing = (
        db.query(BackgroundJob)
        .filter(BackgroundJob.job_type == "backup", BackgroundJob.created_at >= day_start)
        .first()
    )
    if existing:
        return None
    job = BackgroundJob(job_type="backup", payload={"scheduled_for": day_start.date().isoformat()}, run_after=now)
    db.add(job)
    db.commit()
    logger.info("Queued nightly backup job %s", job.id)
    return job


def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.backup")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create", help="Write an encrypted backup now")
    sub.add_parser("list", help="List backup files")
    p_restore = sub.add_parser("restore", help="Restore an encrypted backup file")
    p_restore.add_argument("file", type=Path)
    p_restore.add_argument("--json-output", type=Path, default=None)
    p_restore.add_argument("--yes", action="store_true", help="Confirm replacing the current database")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.command == "list":
        for f in list_backups():
            print(f"{f.name}\t{f.stat().st_size} bytes")
        return 0

    if args.command == "create":
        from app.database import SessionLocal

        db = SessionLocal()
        try:
            print(create_backup(db))
        finally:
            db.close()
        return 0

    decoded_kind = decode_backup(args.file.read_bytes()).kind
    if decoded_kind == KIND_PG_DUMP and not args.yes:
        print("This replaces every table in the current database. Re-run with --yes to confirm.", file=sys.stderr)
        return 2
    print(restore_backup(args.file, json_output=args.json_output))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
