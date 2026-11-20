from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import ApiToken, AuditLog, User, UserSession
from app.security import (
    decrypt_secret,
    encrypt_secret,
    generate_pat_token,
    generate_session_token,
    generate_totp_secret,
    get_master_key_bytes,
    get_totp_provisioning_uri,
    hash_password,
    verify_password,
    verify_totp_code,
)
from app.security.deps import get_current_user, log_audit, require_admin, require_session_user
from app.security.ratelimit import limit_login_attempts
from app.services.seed import seed_database


router = APIRouter(prefix="/api/auth", tags=["auth"])

_DUMMY_PASSWORD_HASH = hash_password("prompt-vault-timing-equalizer")


class SetupRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    enable_totp: bool = False


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    totp_code: Optional[str] = None


class TotpVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


class UserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field("Viewer", pattern="^(Admin|Editor|Viewer)$")


class UserPreferenceUpdate(BaseModel):
    theme_preference: Optional[str] = None
    last_copy_profile: Optional[str] = None


class PatCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    scopes: list[str] = Field(default_factory=lambda: ["read", "copy-only"])
    expires_in_days: Optional[int] = 90


def _set_auth_cookies(response: Response, raw_token: str, csrf_token: str) -> None:
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.secure_cookies,
        samesite="strict",
        max_age=max_age,
        path="/",
    )


@router.get("/status")
def auth_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    user_count = db.query(User).count()
    return {
        "needs_setup": user_count == 0,
        "user_count": user_count,
    }


@router.post("/setup", dependencies=[Depends(limit_login_attempts)])
def first_run_setup(
    payload: SetupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    First-run Setup Wizard (Section 2 #1b):
    Creates the first Admin user, initializes the master encryption key,
    seeds categories, model profiles, and the 2 Lego Brick content chains.
    Never ships with default credentials.
    """
    if db.query(User).count() > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="First-run setup has already been completed.",
        )

    # Ensure master encryption key exists
    _ = get_master_key_bytes()

    totp_raw: Optional[str] = None
    totp_enc: Optional[str] = None
    totp_uri: Optional[str] = None
    if payload.enable_totp:
        totp_raw = generate_totp_secret()
        totp_enc = encrypt_secret(totp_raw)
        totp_uri = get_totp_provisioning_uri(payload.email, totp_raw)

    admin = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        totp_secret=totp_enc,
        totp_enabled=payload.enable_totp,
        role="Admin",
        theme_preference="dark",
        last_copy_profile="generic",
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    admin.owner_id = admin.id
    db.commit()

    seed_database(db, owner_id=admin.id)

    raw_token, token_hash, csrf_token = generate_session_token()
    session = UserSession(
        owner_id=admin.id,
        token_hash=token_hash,
        csrf_token=csrf_token,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.commit()

    log_audit(
        db,
        actor=admin.email,
        action="first_run_setup",
        target=admin.id,
        ip=request.client.host if request.client else None,
        owner_id=admin.id,
    )

    _set_auth_cookies(response, raw_token, csrf_token)
    return {
        "user": {
            "id": admin.id,
            "email": admin.email,
            "role": admin.role,
            "theme_preference": admin.theme_preference,
            "last_copy_profile": admin.last_copy_profile,
            "totp_enabled": admin.totp_enabled,
        },
        "csrf_token": csrf_token,
        "totp_secret": totp_raw,
        "totp_uri": totp_uri,
    }


@router.post("/login", dependencies=[Depends(limit_login_attempts)])
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    client_ip = request.client.host if request.client else None
    now = datetime.now(timezone.utc)

    if not user:
        # Run a hash verification anyway so response time does not reveal which emails exist.
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if user.locked_until:
        locked_until = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Account temporarily locked due to repeated failed logins. Try again after {locked_until.isoformat()}.",
            )
        user.locked_until = None
        user.failed_login_attempts = 0
        db.commit()

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.login_max_attempts:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            log_audit(db, actor=user.email, action="account_lockout", target=user.id, ip=client_ip, owner_id=user.id)
        else:
            log_audit(db, actor=user.email, action="login_failed", target=user.id, ip=client_ip, owner_id=user.id)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if user.totp_enabled and user.totp_secret:
        if not payload.totp_code:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="TOTP two-factor code required")
        secret = decrypt_secret(user.totp_secret)
        if not verify_totp_code(secret, payload.totp_code):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.login_max_attempts:
                user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
                log_audit(db, actor=user.email, action="account_lockout", target=user.id, ip=client_ip, owner_id=user.id)
            else:
                log_audit(db, actor=user.email, action="totp_failed", target=user.id, ip=client_ip, owner_id=user.id)
            db.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid TOTP code")

    user.failed_login_attempts = 0
    user.locked_until = None

    raw_token, token_hash, csrf_token = generate_session_token()
    session = UserSession(
        owner_id=user.id,
        token_hash=token_hash,
        csrf_token=csrf_token,
        ip_address=client_ip,
        user_agent=request.headers.get("User-Agent"),
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.commit()

    log_audit(db, actor=user.email, action="login_success", target=user.id, ip=client_ip, owner_id=user.id)
    _set_auth_cookies(response, raw_token, csrf_token)

    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "theme_preference": user.theme_preference,
            "last_copy_profile": user.last_copy_profile,
            "totp_enabled": user.totp_enabled,
        },
        "csrf_token": csrf_token,
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sess = getattr(request.state, "session_obj", None)
    if sess:
        db.delete(sess)
        db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    log_audit(db, actor=user.email, action="logout", target=user.id, owner_id=user.id)
    return {"ok": True}


@router.get("/me")
def get_me(request: Request, user: User = Depends(get_current_user)) -> dict[str, Any]:
    sess = getattr(request.state, "session_obj", None)
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "theme_preference": user.theme_preference,
            "last_copy_profile": user.last_copy_profile,
            "totp_enabled": user.totp_enabled,
        },
        "csrf_token": sess.csrf_token if sess else None,
    }


@router.patch("/me")
def update_my_preferences(
    payload: UserPreferenceUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.theme_preference in {"light", "dark", "system"}:
        user.theme_preference = payload.theme_preference
    if payload.last_copy_profile in {"generic", "claude", "chatgpt", "gemini"}:
        user.last_copy_profile = payload.last_copy_profile
    db.commit()
    db.refresh(user)
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "theme_preference": user.theme_preference,
        "last_copy_profile": user.last_copy_profile,
    }


@router.post("/totp/setup")
def setup_totp(user: User = Depends(require_session_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    secret = generate_totp_secret()
    user.totp_secret = encrypt_secret(secret)
    user.totp_enabled = False
    db.commit()
    return {
        "secret": secret,
        "provisioning_uri": get_totp_provisioning_uri(user.email, secret),
    }


@router.post("/totp/enable")
def enable_totp(
    payload: TotpVerifyRequest,
    user: User = Depends(require_session_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not user.totp_secret:
        raise HTTPException(status_code=400, detail="Initialize TOTP setup first")
    secret = decrypt_secret(user.totp_secret)
    if not verify_totp_code(secret, payload.code):
        raise HTTPException(status_code=400, detail="Invalid verification code")
    user.totp_enabled = True
    db.commit()
    log_audit(db, actor=user.email, action="totp_enabled", target=user.id, owner_id=user.id)
    return {"ok": True, "totp_enabled": True}


@router.get("/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    users = db.query(User).order_by(User.created_at.asc()).all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "role": u.role,
            "totp_enabled": u.totp_enabled,
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(status_code=400, detail="User with that email already exists")
    u = User(
        owner_id=admin.id,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    log_audit(db, actor=admin.email, action="user_created", target=u.email, details={"role": u.role}, owner_id=admin.id)
    return {
        "id": u.id,
        "email": u.email,
        "role": u.role,
        "totp_enabled": u.totp_enabled,
    }


@router.get("/tokens")
def list_api_tokens(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    tokens = (
        db.query(ApiToken)
        .filter(ApiToken.user_id == user.id, ApiToken.revoked.is_(False))
        .order_by(ApiToken.created_at.desc())
        .all()
    )
    return [
        {
            "id": t.id,
            "name": t.name,
            "token_prefix": t.token_prefix,
            "scopes": t.scopes,
            "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
            "expires_at": t.expires_at.isoformat() if t.expires_at else None,
            "created_at": t.created_at.isoformat(),
        }
        for t in tokens
    ]


@router.post("/tokens", status_code=status.HTTP_201_CREATED)
def create_api_token(
    payload: PatCreateRequest,
    user: User = Depends(require_session_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scopes = {"read", "write", "copy-only"}
    scopes = [s for s in payload.scopes if s in valid_scopes] or ["read", "copy-only"]
    if "write" in scopes and user.role == "Viewer":
        raise HTTPException(status_code=403, detail="Viewers cannot create tokens with 'write' scope")

    raw_token, token_hash, prefix = generate_pat_token()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days
        else None
    )
    pat = ApiToken(
        owner_id=user.id,
        user_id=user.id,
        name=payload.name,
        token_hash=token_hash,
        token_prefix=prefix,
        scopes=scopes,
        expires_at=expires_at,
    )
    db.add(pat)
    db.commit()
    db.refresh(pat)
    log_audit(db, actor=user.email, action="pat_created", target=pat.name, details={"scopes": scopes}, owner_id=user.id)
    return {
        "id": pat.id,
        "name": pat.name,
        "token": raw_token,  # Returned only once upon creation
        "token_prefix": pat.token_prefix,
        "scopes": pat.scopes,
        "expires_at": pat.expires_at.isoformat() if pat.expires_at else None,
    }


@router.delete("/tokens/{token_id}")
def revoke_api_token(
    token_id: str,
    user: User = Depends(require_session_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    pat = db.query(ApiToken).filter(ApiToken.id == token_id, ApiToken.user_id == user.id).first()
    if not pat:
        raise HTTPException(status_code=404, detail="API token not found")
    pat.revoked = True
    db.commit()
    log_audit(db, actor=user.email, action="pat_revoked", target=pat.name, owner_id=user.id)
    return {"ok": True}


@router.get("/audit-log")
def get_audit_log(
    limit: int = 100,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    logs = db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(min(limit, 500)).all()
    return [
        {
            "id": l.id,
            "actor": l.actor,
            "action": l.action,
            "target": l.target,
            "details": l.details,
            "ip": l.ip,
            "timestamp": l.timestamp.isoformat(),
        }
        for l in logs
    ]
