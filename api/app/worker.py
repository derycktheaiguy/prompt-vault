import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy.orm import Session
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import BackgroundJob, ExportJob, Prompt
from app.security import encrypt_secret
from app.services.export import generate_export_payload
from app.services.librarian import auto_file_prompt, deterministic_text_embedding


HEARTBEAT_FILE = Path("/tmp/worker_heartbeat")


def touch_heartbeat() -> None:
    HEARTBEAT_FILE.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")


def run_encrypted_backup(db: Session) -> str:
    """
    Creates an encrypted JSON snapshot backup of the entire Prompt Vault database
    using AES-256-GCM and prunes backups older than BACKUP_RETENTION_DAYS (default 14).
    """
    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)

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
    encrypted_str = encrypt_secret(raw_bytes.decode("utf-8"))
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_file = backup_dir / f"prompt_vault_backup_{ts}.enc"
    out_file.write_text(encrypted_str, encoding="utf-8")

    # Prune backups older than retention window
    cutoff = time.time() - (settings.backup_retention_days * 86400)
    for f in backup_dir.glob("prompt_vault_backup_*.enc"):
        if f.stat().st_mtime < cutoff:
            try:
                f.unlink()
            except OSError:
                pass

    return str(out_file)


def cleanup_expired_exports(db: Session) -> int:
    now = datetime.now(timezone.utc)
    expired = db.query(ExportJob).filter(ExportJob.expires_at < now).all()
    removed = 0
    for job in expired:
        if job.file_path and os.path.exists(job.file_path):
            try:
                os.remove(job.file_path)
            except OSError:
                pass
        db.delete(job)
        removed += 1
    db.commit()
    return removed


async def process_one_job(db: Session, job: BackgroundJob) -> None:
    job.status = "running"
    job.attempts += 1
    db.commit()

    try:
        if job.job_type == "auto_file":
            prompt_id = job.payload.get("prompt_id")
            p = db.query(Prompt).filter(Prompt.id == prompt_id).first()
            if p:
                p.filing_suggestion = await auto_file_prompt(db, p.body, exclude_prompt_id=p.id)
                db.commit()

        elif job.job_type == "embed_prompt":
            prompt_id = job.payload.get("prompt_id")
            p = db.query(Prompt).filter(Prompt.id == prompt_id).first()
            if p:
                vec = deterministic_text_embedding(p.body)
                p.embedding = vec
                p.embedding_dim = len(vec)
                db.commit()

        elif job.job_type == "reembed_all":
            for p in db.query(Prompt).all():
                vec = deterministic_text_embedding(p.body)
                p.embedding = vec
                p.embedding_dim = len(vec)
            db.commit()

        elif job.job_type == "backup":
            run_encrypted_backup(db)

        elif job.job_type == "cleanup_exports":
            cleanup_expired_exports(db)

        job.status = "completed"
        job.error_message = None
        db.commit()
    except Exception as exc:
        job.status = "failed" if job.attempts >= 3 else "pending"
        job.error_message = str(exc)
        job.run_after = datetime.now(timezone.utc) + timedelta(seconds=30 * job.attempts)
        db.commit()


async def worker_loop() -> None:
    Base.metadata.create_all(bind=engine)
    last_cleanup = 0.0
    while True:
        touch_heartbeat()
        db = SessionLocal()
        try:
            now = datetime.now(timezone.utc)
            job = (
                db.query(BackgroundJob)
                .filter(BackgroundJob.status == "pending", BackgroundJob.run_after <= now)
                .order_by(BackgroundJob.created_at.asc())
                .first()
            )
            if job:
                await process_one_job(db, job)

            if time.time() - last_cleanup > 3600:
                cleanup_expired_exports(db)
                last_cleanup = time.time()
        finally:
            db.close()
        await asyncio.sleep(2.0)


if __name__ == "__main__":
    asyncio.run(worker_loop())
