import secrets
from datetime import datetime, timezone
from typing import Optional
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import ApiToken, AuditLog, User, UserSession
from app.security import hash_token


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# Personal Access Token scopes (route templates, as FastAPI matched them).
#   copy-only: browse the library and copy prompts. Nothing else.
#   read:      every GET, plus copy, render, lint and export. No changes.
#   write:     everything the user's role allows, except session-only actions.
# A token holding several scopes gets the union. Admin-only and account-security
# actions never accept a token at all (see require_admin, require_session_user).
COPY_ROUTES = {
    ("POST", "/api/prompts/{prompt_id}/copy"),
    ("POST", "/api/chains/{chain_id}/copy"),
}
COPY_ONLY_READ_ROUTES = {
    "/api/auth/me",
    "/api/prompts",
    "/api/prompts/{prompt_id}",
    "/api/favorites",
    "/api/categories",
    "/api/tags",
    "/api/chains",
    "/api/presets",
    "/api/profiles",
}
READ_SCOPE_POST_ROUTES = {
    ("POST", "/api/export"),
    ("POST", "/api/profiles/render"),
    ("POST", "/api/linter/check"),
}


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", request.url.path)


def pat_allows(scopes: list[str], method: str, route: str) -> bool:
    method = method.upper()
    if method == "HEAD":
        method = "GET"
    granted = set(scopes)
    if "write" in granted:
        return True
    if (method, route) in COPY_ROUTES:
        return bool(granted & {"read", "copy-only"})
    if "read" in granted:
        return method in SAFE_METHODS or (method, route) in READ_SCOPE_POST_ROUTES
    if "copy-only" in granted:
        return method == "GET" and route in COPY_ONLY_READ_ROUTES
    return False


def log_audit(
    db: Session,
    actor: str,
    action: str,
    target: Optional[str] = None,
    details: Optional[dict] = None,
    ip: Optional[str] = None,
    owner_id: Optional[str] = None,
) -> None:
    entry = AuditLog(
        owner_id=owner_id,
        actor=actor,
        action=action,
        target=target,
        details=details or {},
        ip=ip,
    )
    db.add(entry)
    db.commit()


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """
    Authenticates either via:
    1. Personal Access Token (`Authorization: Bearer pv_pat_...`)
    2. Session Cookie (`pv_session`) + CSRF verification on state-changing requests.
    """
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        raw_pat = auth_header.removeprefix("Bearer ").strip()
        th = hash_token(raw_pat)
        pat = db.query(ApiToken).filter(ApiToken.token_hash == th, ApiToken.revoked.is_(False)).first()
        if not pat:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked API token")
        now = datetime.now(timezone.utc)
        if pat.expires_at:
            exp = pat.expires_at if pat.expires_at.tzinfo else pat.expires_at.replace(tzinfo=timezone.utc)
            if exp < now:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API token expired")
        scopes = list(pat.scopes or [])
        if not pat_allows(scopes, request.method, _route_template(request)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This API token's scopes ({', '.join(scopes) or 'none'}) do not allow this request",
            )
        pat.last_used_at = now
        db.commit()
        request.state.auth_method = "pat"
        request.state.pat_scopes = scopes
        user = db.query(User).filter(User.id == pat.user_id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
        return user

    raw_cookie = request.cookies.get(settings.session_cookie_name)
    if not raw_cookie:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    th = hash_token(raw_cookie)
    session = db.query(UserSession).filter(UserSession.token_hash == th).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")

    now = datetime.now(timezone.utc)
    exp = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        db.delete(session)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    # Enforce CSRF on state-changing requests using cookie auth
    if request.method not in SAFE_METHODS:
        csrf_header = request.headers.get("X-CSRF-Token", "")
        if not csrf_header or not secrets.compare_digest(csrf_header, session.csrf_token or ""):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid")

    request.state.auth_method = "session"
    request.state.session_obj = session
    user = db.query(User).filter(User.id == session.owner_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


def require_session_user(request: Request, user: User = Depends(get_current_user)) -> User:
    """
    Account-security actions (minting API tokens, changing 2FA) need an interactive
    login session. A Personal Access Token can never be used to create another token
    or reset two-factor, so a leaked read-only token cannot escalate itself.
    """
    if getattr(request.state, "auth_method", "") != "session":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action requires an interactive login session, not an API token",
        )
    return user


def require_editor(request: Request, user: User = Depends(get_current_user)) -> User:
    if getattr(request.state, "auth_method", "") == "pat":
        scopes = getattr(request.state, "pat_scopes", [])
        if "write" not in scopes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="PAT requires 'write' scope")
    if user.role not in {"Admin", "Editor"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Editor or Admin role required")
    return user


def require_admin(request: Request, user: User = Depends(get_current_user)) -> User:
    """
    Providers, API keys, users, policies, settings and the audit log are managed
    only from an interactive Admin login, never with an API token. A leaked token,
    even a write token, cannot change provider keys or base URLs, add users, or
    read the audit log.
    """
    if getattr(request.state, "auth_method", "") != "session":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin actions require an interactive login session, not an API token",
        )
    if user.role != "Admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user
