import asyncio
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import BackgroundJob, ExportJob, Prompt
from app.backup import create_backup, schedule_nightly_backup
from app.services.librarian import auto_file_prompt, deterministic_text_embedding


HEARTBEAT_FILE = Path("/tmp/worker_heartbeat")


def touch_heartbeat() -> None:
    HEARTBEAT_FILE.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")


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
            create_backup(db)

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
    last_cleanup = 0.0
    last_backup_check = 0.0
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

            if time.time() - last_backup_check > 60:
                schedule_nightly_backup(db)
                last_backup_check = time.time()
        finally:
            db.close()
        await asyncio.sleep(2.0)


if __name__ == "__main__":
    asyncio.run(worker_loop())
