from contextlib import asynccontextmanager
from typing import Any
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import SessionLocal
from app.migrations import upgrade_database
from app.routes import agent, auth, prompts, providers
from app.security import get_master_key_bytes
from app.services.seed import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail at startup, not on the first encrypt, if the master key is unavailable.
    get_master_key_bytes()
    upgrade_database()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Self-hosted prompt library, universal LLM provider layer, Clarity Engine, and frontier model formatter.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "https://localhost:8443"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(prompts.router)
app.include_router(providers.router)
app.include_router(agent.router)


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "prompt-vault-api",
        "version": "1.0.0",
    }
