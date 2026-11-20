"""Tests for schema migrations, encrypted backups and restore, and rate limits.

These run against SQLite locally and against PostgreSQL in CI (TEST_DATABASE_URL).
The PostgreSQL backup and restore round trip only runs where pg_dump exists and
the database is PostgreSQL, which CI guarantees.
"""
import json
import os
import shutil
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_production.db")
os.environ.setdefault("MASTER_KEY", "test-master-secret-key-for-production-checks")
os.environ["SECURE_COOKIES"] = "false"

from alembic import command  # noqa: E402
from sqlalchemy import inspect, text  # noqa: E402

from app import backup  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.migrations import _alembic_config, head_revision, upgrade_database  # noqa: E402
from app.models import BackgroundJob, Category, Prompt  # noqa: E402
from app.security import decrypt_bytes, encrypt_bytes, encrypt_secret  # noqa: E402
from app.security.ratelimit import SlidingWindowLimiter  # noqa: E402


def _drop_everything() -> None:
    Base.metadata.drop_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture
def clean_db():
    _drop_everything()
    yield
    _drop_everything()
    engine.dispose()


@pytest.fixture
def migrated_db(clean_db):
    upgrade_database()
    yield


# -------------------- Migrations --------------------

def test_upgrade_creates_full_schema_on_empty_database(clean_db):
    revision = upgrade_database()
    assert revision == head_revision()
    tables = set(inspect(engine).get_table_names())
    assert set(Base.metadata.tables.keys()) <= tables
    assert "alembic_version" in tables


def test_legacy_create_all_database_is_adopted_without_data_loss(clean_db):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    db.add(Category(name="Legacy Category", slug="legacy-category"))
    db.commit()
    db.close()

    assert upgrade_database() == head_revision()

    db = SessionLocal()
    try:
        assert db.query(Category).filter(Category.slug == "legacy-category").count() == 1
    finally:
        db.close()


def test_upgrade_is_idempotent(migrated_db):
    assert upgrade_database() == head_revision()


def test_models_and_migrations_have_no_drift(migrated_db):
    # Fails if a model changed without a matching migration in api/migrations/versions.
    with engine.connect() as conn:
        command.check(_alembic_config(conn))


# -------------------- Encryption and backups --------------------

def test_encrypt_bytes_round_trip_and_tamper_detection():
    blob = encrypt_bytes(b"\x00binary\xffpayload", associated_data=b"hdr")
    assert decrypt_bytes(blob, associated_data=b"hdr") == b"\x00binary\xffpayload"
    with pytest.raises(Exception):
        decrypt_bytes(blob, associated_data=b"other")
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(Exception):
        decrypt_bytes(tampered, associated_data=b"hdr")


def test_backup_kind_cannot_be_relabeled():
    encoded = backup.encode_backup(backup.KIND_PG_DUMP, b"dump-bytes")
    assert backup.decode_backup(encoded).data == b"dump-bytes"
    relabeled = backup.MAGIC + backup.KIND_JSON_EXPORT + encoded[len(backup.MAGIC) + 1:]
    with pytest.raises(Exception):
        backup.decode_backup(relabeled)


def test_legacy_text_backups_still_decode():
    legacy = encrypt_secret(json.dumps({"prompts": []})).encode("utf-8")
    decoded = backup.decode_backup(legacy)
    assert decoded.kind == backup.KIND_JSON_EXPORT
    assert json.loads(decoded.data) == {"prompts": []}


def test_nightly_schedule_queues_one_job_per_day(migrated_db, monkeypatch):
    monkeypatch.setattr(settings, "backup_hour_utc", 3)
    db = SessionLocal()
    try:
        early = datetime(2026, 11, 20, 2, 30, tzinfo=timezone.utc)
        assert backup.schedule_nightly_backup(db, now=early) is None

        on_time = datetime(2026, 11, 20, 3, 0, tzinfo=timezone.utc)
        job = backup.schedule_nightly_backup(db, now=on_time)
        assert job is not None and job.job_type == "backup"
        # BackgroundJob.created_at defaults to the real clock, so pin it to the scheduled day.
        job.created_at = on_time
        db.commit()

        later_same_day = datetime(2026, 11, 20, 22, 0, tzinfo=timezone.utc)
        assert backup.schedule_nightly_backup(db, now=later_same_day) is None

        next_day = datetime(2026, 11, 21, 4, 0, tzinfo=timezone.utc)
        assert backup.schedule_nightly_backup(db, now=next_day) is not None
        assert db.query(BackgroundJob).filter(BackgroundJob.job_type == "backup").count() == 2
    finally:
        db.close()


def test_prune_removes_only_expired_backups(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "backup_retention_days", 14)
    old = tmp_path / f"{backup.FILE_PREFIX}20260101_000000.pgdump.enc"
    fresh = tmp_path / f"{backup.FILE_PREFIX}20261120_000000.pgdump.enc"
    unrelated = tmp_path / "notes.txt"
    for f in (old, fresh, unrelated):
        f.write_bytes(b"x")
    stale = (datetime.now(timezone.utc) - timedelta(days=15)).timestamp()
    os.utime(old, (stale, stale))
    os.utime(unrelated, (stale, stale))

    assert backup.prune_old_backups(tmp_path) == 1
    assert not old.exists() and fresh.exists() and unrelated.exists()


def test_backup_file_is_private_and_decrypts(migrated_db, tmp_path, monkeypatch):
    if backup.is_postgres() and not shutil.which("pg_dump"):
        pytest.skip("pg_dump is not installed")
    monkeypatch.setattr(settings, "backup_dir", str(tmp_path))
    db = SessionLocal()
    try:
        out = backup.create_backup(db)
    finally:
        db.close()
    assert out.exists()
    assert (out.stat().st_mode & 0o777) == 0o600
    assert b"Prompt" not in out.read_bytes()  # nothing readable on disk
    decoded = backup.decode_backup(out.read_bytes())
    if backup.is_postgres():
        assert decoded.kind == backup.KIND_PG_DUMP
        assert decoded.data.startswith(b"PGDMP")
    else:
        assert decoded.kind == backup.KIND_JSON_EXPORT
        json.loads(decoded.data)
    assert backup.list_backups() == [out]


@pytest.mark.skipif(
    not (backup.is_postgres() and shutil.which("pg_dump") and shutil.which("pg_restore")),
    reason="PostgreSQL backup and restore round trip needs a PostgreSQL TEST_DATABASE_URL and pg_dump/pg_restore",
)
def test_postgres_backup_and_restore_round_trip(migrated_db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "backup_dir", str(tmp_path))
    db = SessionLocal()
    try:
        cat = Category(name="Restore Check", slug="restore-check")
        db.add(cat)
        db.flush()
        db.add(Prompt(title="Survives restore", body="Body that must come back.", category_id=cat.id))
        db.commit()
        out = backup.create_backup(db)

        db.query(Prompt).filter(Prompt.title == "Survives restore").delete()
        db.add(Category(name="Added after backup", slug="added-after-backup"))
        db.commit()
    finally:
        db.close()
    engine.dispose()

    message = backup.restore_backup(out)
    assert "Restored PostgreSQL backup" in message

    db = SessionLocal()
    try:
        assert db.query(Prompt).filter(Prompt.title == "Survives restore").count() == 1
        assert db.query(Category).filter(Category.slug == "added-after-backup").count() == 0
    finally:
        db.close()
    assert upgrade_database() == head_revision()


# -------------------- Rate limits --------------------

def test_sliding_window_limiter_blocks_and_recovers():
    lim = SlidingWindowLimiter()
    for i in range(3):
        assert lim.hit("k", 3, window=60, now=100.0 + i) == (True, 0)
    allowed, retry_after = lim.hit("k", 3, window=60, now=110.0)
    assert allowed is False and retry_after == 50
    assert lim.hit("other", 3, window=60, now=110.0)[0] is True
    assert lim.hit("k", 3, window=60, now=160.5)[0] is True


def test_login_is_rate_limited_per_ip(migrated_db, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_per_minute", 3)
    with TestClient(app) as client:
        creds = {"email": "nobody@example.com", "password": "wrong-password-123"}
        for _ in range(3):
            assert client.post("/api/auth/login", json=creds).status_code == 401
        blocked = client.post("/api/auth/login", json=creds)
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) >= 1


def test_agent_endpoints_are_rate_limited_per_user(migrated_db, monkeypatch):
    monkeypatch.setattr(settings, "agent_rate_limit_per_minute", 2)
    with TestClient(app) as client:
        setup = client.post(
            "/api/auth/setup",
            json={"email": "owner@example.com", "password": "SuperSecurePassword!2026"},
        )
        assert setup.status_code == 200, setup.text
        headers = {"X-CSRF-Token": setup.json()["csrf_token"]}
        body = {"text": "Write a cold email to a SaaS VP of Sales.", "run_auto_file": False}
        for _ in range(2):
            r = client.post("/api/inbox/capture", json=body, headers=headers)
            assert r.status_code == 201, r.text
        blocked = client.post("/api/inbox/capture", json=body, headers=headers)
        assert blocked.status_code == 429


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can read any file")
def test_unreadable_master_key_explains_the_fix(monkeypatch, tmp_path):
    from app import security

    key = tmp_path / "master.key"
    key.write_text("some-key", encoding="utf-8")
    key.chmod(0o000)
    monkeypatch.setattr(security.settings, "master_key_env", "")
    monkeypatch.setattr(security.settings, "master_key_file", str(key))
    try:
        with pytest.raises(RuntimeError, match="SECRETS_GID"):
            security.get_master_key_bytes()
    finally:
        key.chmod(0o600)
