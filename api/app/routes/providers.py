from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import LLMCall, ModelAssignment, Provider, ProviderPolicy, Setting, User
from app.security import encrypt_secret, mask_api_key
from app.security.deps import get_current_user, log_audit, require_admin
from app.security.ratelimit import limit_agent_calls
from app.services.policy import POLICY_PRESETS, is_local_only_mode_enabled, is_provider_allowed
from app.services.providers import build_adapter
from app.services.providers.presets import PROVIDER_PRESETS


router = APIRouter(prefix="/api", tags=["providers"])


class ProviderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    type: str = Field("openai_compatible", pattern="^(openai_compatible|ollama_native)$")
    preset_id: Optional[str] = None
    base_url: str = Field(..., min_length=7, max_length=512)
    api_key: Optional[str] = None
    origin: str = Field("US", min_length=2, max_length=32)
    enabled: bool = True
    is_local: bool = False
    timeout_seconds: int = Field(30, ge=2, le=300)
    max_retries: int = Field(2, ge=0, le=5)
    # None means use DEFAULT_DAILY_SPEND_CAP_USD from the environment.
    daily_cap_usd: Optional[float] = Field(None, ge=0.0)


class ProviderUpdate(BaseModel):
    name: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    origin: Optional[str] = None
    enabled: Optional[bool] = None
    is_local: Optional[bool] = None
    timeout_seconds: Optional[int] = None
    max_retries: Optional[int] = None
    daily_cap_usd: Optional[float] = None


class AssignmentCreate(BaseModel):
    task: str = Field(..., pattern="^(filing|building|improving|embedding)$")
    provider_id: str
    model_id: str
    fallback_order: int = 0


class PolicyActivateRequest(BaseModel):
    preset_key: Optional[str] = None
    policy_id: Optional[str] = None


class CustomPolicyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    mode: str = Field("allow", pattern="^(allow|block)$")
    rules: dict[str, Any]
    is_active: bool = True


class SettingUpdate(BaseModel):
    value: dict[str, Any]


def _validate_base_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provider base_url must use http:// or https:// with a valid host.",
        )
    return url.strip().rstrip("/")


def _serialize_provider(db: Session, p: Provider) -> dict[str, Any]:
    allowed, reason = is_provider_allowed(db, p, log_blocked=False)
    return {
        "id": p.id,
        "name": p.name,
        "type": p.type,
        "preset_id": p.preset_id,
        "base_url": p.base_url,
        "api_key_masked": p.api_key_masked,
        "has_api_key": bool(p.api_key_encrypted),
        "origin": p.origin,
        "enabled": p.enabled,
        "is_local": p.is_local,
        "timeout_seconds": p.timeout_seconds,
        "max_retries": p.max_retries,
        "daily_cap_usd": p.daily_cap_usd,
        "cached_models": p.cached_models or [],
        "allowed_by_policy": allowed,
        "policy_status": reason,
    }


@router.get("/providers/presets")
def get_provider_presets(user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    return PROVIDER_PRESETS


@router.get("/providers")
def list_providers(
    include_blocked: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """
    Lists providers. Never returns raw API keys (only `api_key_masked`).
    By default hides blocked providers for non-admin pickers unless `include_blocked=True`.
    """
    providers = db.query(Provider).order_by(Provider.name.asc()).all()
    out: list[dict[str, Any]] = []
    for p in providers:
        ser = _serialize_provider(db, p)
        if not include_blocked and not ser["allowed_by_policy"]:
            continue
        out.append(ser)
    return out


@router.post("/providers", status_code=status.HTTP_201_CREATED)
def create_provider(
    payload: ProviderCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    base_url = _validate_base_url(payload.base_url)
    if db.query(Provider).filter(Provider.name == payload.name.strip()).first():
        raise HTTPException(status_code=400, detail="A provider with that name already exists")

    enc_key = encrypt_secret(payload.api_key) if payload.api_key else None
    masked = mask_api_key(payload.api_key) if payload.api_key else None

    prov = Provider(
        owner_id=admin.id,
        name=payload.name.strip(),
        type=payload.type,
        preset_id=payload.preset_id,
        base_url=base_url,
        api_key_encrypted=enc_key,
        api_key_masked=masked,
        origin=payload.origin.upper().strip(),
        enabled=payload.enabled,
        is_local=payload.is_local,
        timeout_seconds=payload.timeout_seconds,
        max_retries=payload.max_retries,
        daily_cap_usd=(
            payload.daily_cap_usd if payload.daily_cap_usd is not None else settings.default_daily_spend_cap_usd
        ),
    )
    db.add(prov)
    db.commit()
    db.refresh(prov)
    log_audit(
        db,
        actor=admin.email,
        action="provider_created",
        target=prov.name,
        details={"type": prov.type, "origin": prov.origin, "is_local": prov.is_local},
        owner_id=admin.id,
    )
    return _serialize_provider(db, prov)


@router.patch("/providers/{provider_id}")
def update_provider(
    provider_id: str,
    payload: ProviderUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prov = db.query(Provider).filter(Provider.id == provider_id).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Provider not found")

    if payload.name is not None:
        prov.name = payload.name.strip()
    if payload.base_url is not None:
        prov.base_url = _validate_base_url(payload.base_url)
    if payload.api_key is not None:
        if payload.api_key == "":
            prov.api_key_encrypted = None
            prov.api_key_masked = None
        else:
            prov.api_key_encrypted = encrypt_secret(payload.api_key)
            prov.api_key_masked = mask_api_key(payload.api_key)
        log_audit(db, actor=admin.email, action="provider_key_updated", target=prov.name, owner_id=admin.id)
    if payload.origin is not None:
        prov.origin = payload.origin.upper().strip()
    if payload.enabled is not None:
        prov.enabled = payload.enabled
    if payload.is_local is not None:
        prov.is_local = payload.is_local
    if payload.timeout_seconds is not None:
        prov.timeout_seconds = payload.timeout_seconds
    if payload.max_retries is not None:
        prov.max_retries = payload.max_retries
    if payload.daily_cap_usd is not None:
        prov.daily_cap_usd = payload.daily_cap_usd

    db.commit()
    db.refresh(prov)
    return _serialize_provider(db, prov)


@router.delete("/providers/{provider_id}")
def delete_provider(
    provider_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prov = db.query(Provider).filter(Provider.id == provider_id).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Provider not found")
    name = prov.name
    db.delete(prov)
    db.commit()
    log_audit(db, actor=admin.email, action="provider_deleted", target=name, owner_id=admin.id)
    return {"ok": True}


@router.post("/providers/{provider_id}/test", dependencies=[Depends(limit_agent_calls)])
async def test_provider_connection(
    provider_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Section 10 Test Connection:
    Enforces Local Only Mode & Provider Policy before calling `health_check()` and `list_models()`.
    Updates `cached_models` live from the provider.
    """
    prov = db.query(Provider).filter(Provider.id == provider_id).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Provider not found")

    allowed, reason = is_provider_allowed(db, prov, log_blocked=True, actor=admin.email)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    adapter = build_adapter(prov)
    try:
        health = await adapter.health_check()
        prov.cached_models = health.get("models", [])
        db.commit()
        return health
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.get("/providers/{provider_id}/models", dependencies=[Depends(limit_agent_calls)])
async def list_provider_models_live(
    provider_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prov = db.query(Provider).filter(Provider.id == provider_id).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Provider not found")
    allowed, reason = is_provider_allowed(db, prov, log_blocked=True, actor=user.email)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)
    adapter = build_adapter(prov)
    try:
        models = await adapter.list_models()
        prov.cached_models = models
        db.commit()
        return {"provider_id": prov.id, "models": models}
    except Exception as exc:
        if prov.cached_models:
            return {"provider_id": prov.id, "models": prov.cached_models, "cached": True, "warning": str(exc)}
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


# -------------------- Per-Task Model Assignments & Fallbacks --------------------

@router.get("/model-assignments")
def list_model_assignments(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        db.query(ModelAssignment)
        .order_by(ModelAssignment.task.asc(), ModelAssignment.fallback_order.asc())
        .all()
    )
    out = []
    for r in rows:
        prov = db.query(Provider).filter(Provider.id == r.provider_id).first()
        if not prov:
            continue
        allowed, _ = is_provider_allowed(db, prov)
        out.append(
            {
                "id": r.id,
                "task": r.task,
                "provider_id": r.provider_id,
                "provider_name": prov.name,
                "model_id": r.model_id,
                "fallback_order": r.fallback_order,
                "allowed_by_policy": allowed,
            }
        )
    return out


@router.post("/model-assignments", status_code=status.HTTP_201_CREATED)
def set_model_assignment(
    payload: AssignmentCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prov = db.query(Provider).filter(Provider.id == payload.provider_id).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Provider not found")

    existing = (
        db.query(ModelAssignment)
        .filter(
            ModelAssignment.task == payload.task,
            ModelAssignment.fallback_order == payload.fallback_order,
        )
        .first()
    )
    if existing:
        existing.provider_id = payload.provider_id
        existing.model_id = payload.model_id
        db.commit()
        db.refresh(existing)
        a = existing
    else:
        a = ModelAssignment(
            owner_id=admin.id,
            task=payload.task,
            provider_id=payload.provider_id,
            model_id=payload.model_id,
            fallback_order=payload.fallback_order,
        )
        db.add(a)
        db.commit()
        db.refresh(a)

    return {
        "id": a.id,
        "task": a.task,
        "provider_id": a.provider_id,
        "model_id": a.model_id,
        "fallback_order": a.fallback_order,
    }


# -------------------- Provider Policy & Local Only Mode --------------------

@router.get("/policies")
def list_provider_policies(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    policies = db.query(ProviderPolicy).order_by(ProviderPolicy.name.asc()).all()
    return {
        "local_only_mode": is_local_only_mode_enabled(db),
        "policies": [
            {
                "id": p.id,
                "name": p.name,
                "mode": p.mode,
                "is_active": p.is_active,
                "rules": p.rules,
            }
            for p in policies
        ],
    }


@router.post("/policies/activate")
def activate_provider_policy(
    payload: PolicyActivateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target: ProviderPolicy | None = None
    if payload.preset_key and payload.preset_key in POLICY_PRESETS:
        spec = POLICY_PRESETS[payload.preset_key]
        target = db.query(ProviderPolicy).filter(ProviderPolicy.name == spec["name"]).first()
        if not target:
            target = ProviderPolicy(
                owner_id=admin.id,
                name=spec["name"],
                mode=spec["mode"],
                rules=spec["rules"],
                is_active=True,
            )
            db.add(target)
            db.flush()
    elif payload.policy_id:
        target = db.query(ProviderPolicy).filter(ProviderPolicy.id == payload.policy_id).first()

    if not target:
        raise HTTPException(status_code=404, detail="Policy not found")

    for p in db.query(ProviderPolicy).all():
        p.is_active = p.id == target.id

    db.commit()
    log_audit(db, actor=admin.email, action="provider_policy_activated", target=target.name, owner_id=admin.id)
    return {"id": target.id, "name": target.name, "is_active": True, "rules": target.rules}


@router.post("/policies", status_code=status.HTTP_201_CREATED)
def create_custom_policy(
    payload: CustomPolicyCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.is_active:
        for p in db.query(ProviderPolicy).all():
            p.is_active = False
    pol = ProviderPolicy(
        owner_id=admin.id,
        name=payload.name.strip(),
        mode=payload.mode,
        rules=payload.rules,
        is_active=payload.is_active,
    )
    db.add(pol)
    db.commit()
    db.refresh(pol)
    log_audit(db, actor=admin.email, action="provider_policy_created", target=pol.name, owner_id=admin.id)
    return {"id": pol.id, "name": pol.name, "mode": pol.mode, "is_active": pol.is_active, "rules": pol.rules}


# -------------------- Settings & Usage Tracking --------------------

@router.get("/settings")
def get_all_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.query(Setting).all()
    return {
        r.key: {
            "value": r.value,
            "version": r.version,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    }


@router.put("/settings/{key}")
def update_setting(
    key: str,
    payload: SettingUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    s = db.query(Setting).filter(Setting.key == key).first()
    if s:
        s.value = payload.value
        s.version = (s.version or 1) + 1
    else:
        s = Setting(owner_id=admin.id, key=key, value=payload.value, version=1)
        db.add(s)
    db.commit()
    db.refresh(s)
    log_audit(db, actor=admin.email, action="setting_updated", target=key, details={"version": s.version}, owner_id=admin.id)
    return {"key": s.key, "value": s.value, "version": s.version}


@router.get("/usage")
def get_llm_usage_totals(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    calls_today = db.query(LLMCall).filter(LLMCall.created_at >= today_start).all()
    total_tokens_in = sum(c.tokens_in for c in calls_today)
    total_tokens_out = sum(c.tokens_out for c in calls_today)
    total_cost_today = round(sum(c.cost_estimate for c in calls_today), 4)

    all_calls_count = db.query(func.count(LLMCall.id)).scalar() or 0
    return {
        "today": {
            "call_count": len(calls_today),
            "tokens_in": total_tokens_in,
            "tokens_out": total_tokens_out,
            "estimated_cost_usd": total_cost_today,
        },
        "total_calls_all_time": int(all_calls_count),
    }
