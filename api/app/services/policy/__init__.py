from typing import Any
from sqlalchemy.orm import Session
from app.models import Provider, ProviderPolicy, Setting
from app.security.deps import log_audit


POLICY_PRESETS: dict[str, dict[str, Any]] = {
    "all_providers": {
        "name": "All providers",
        "mode": "allow",
        "rules": {
            "allow_all": True,
            "allowed_origins": [],
            "allowed_names": [],
            "blocked_origins": [],
            "blocked_names": [],
        },
    },
    "us_frontier_only": {
        "name": "US frontier only",
        "mode": "allow",
        "rules": {
            "allow_all": False,
            "allowed_origins": ["US", "LOCAL"],
            "allowed_names": [
                "OpenAI",
                "Anthropic",
                "Google",
                "OpenRouter",
                "Ollama (Local)",
                "Ollama Cloud",
                "LM Studio",
                "NVIDIA NIM (Hosted)",
                "NVIDIA NIM (Self-Hosted)",
            ],
            "blocked_origins": ["CN", "RU"],
            "blocked_names": ["DeepSeek"],
        },
    },
    "local_only": {
        "name": "Local only",
        "mode": "allow",
        "rules": {
            "allow_all": False,
            "local_only": True,
            "allowed_origins": ["LOCAL"],
            "allowed_names": [],
            "blocked_origins": [],
            "blocked_names": [],
        },
    },
}


def is_local_only_mode_enabled(db: Session) -> bool:
    s = db.query(Setting).filter(Setting.key == "local_only_mode").first()
    if not s or not isinstance(s.value, dict):
        return False
    return bool(s.value.get("enabled", False))


def get_active_policy(db: Session) -> ProviderPolicy | None:
    return db.query(ProviderPolicy).filter(ProviderPolicy.is_active.is_(True)).first()


def is_provider_allowed(
    db: Session,
    provider: Provider,
    log_blocked: bool = False,
    actor: str = "system",
) -> tuple[bool, str]:
    """
    Checks whether a provider is permitted under:
    1. Provider enabled state
    2. Local Only Mode setting
    3. Active Provider Policy (by name, country of origin, or local status)
    """
    if not provider.enabled:
        return False, f"Provider '{provider.name}' is disabled."

    if is_local_only_mode_enabled(db) and not provider.is_local:
        if log_blocked:
            log_audit(
                db,
                actor=actor,
                action="provider_blocked",
                target=provider.name,
                details={"reason": "Local Only Mode is enabled"},
            )
        return False, f"Provider '{provider.name}' blocked by Local Only Mode."

    policy = get_active_policy(db)
    if not policy:
        return True, "Allowed (no active restriction policy)"

    rules = policy.rules or {}
    if rules.get("allow_all") is True and policy.mode == "allow":
        return True, "Allowed by 'All providers' policy"

    if rules.get("local_only") is True and not provider.is_local:
        if log_blocked:
            log_audit(
                db,
                actor=actor,
                action="provider_blocked",
                target=provider.name,
                details={"policy": policy.name, "reason": "Policy requires local provider"},
            )
        return False, f"Provider '{provider.name}' blocked by policy '{policy.name}' (local only)."

    origin = (provider.origin or "").upper()
    name_lower = (provider.name or "").lower()

    blocked_origins = [o.upper() for o in rules.get("blocked_origins", [])]
    blocked_names = [n.lower() for n in rules.get("blocked_names", [])]
    if origin in blocked_origins or name_lower in blocked_names:
        if log_blocked:
            log_audit(
                db,
                actor=actor,
                action="provider_blocked",
                target=provider.name,
                details={"policy": policy.name, "origin": origin},
            )
        return False, f"Provider '{provider.name}' (origin: {origin}) is blocked by policy '{policy.name}'."

    if policy.mode == "allow":
        if provider.is_local:
            return True, "Allowed local provider"
        allowed_origins = [o.upper() for o in rules.get("allowed_origins", [])]
        allowed_names = [n.lower() for n in rules.get("allowed_names", [])]
        if allowed_origins and origin not in allowed_origins:
            if log_blocked:
                log_audit(
                    db,
                    actor=actor,
                    action="provider_blocked",
                    target=provider.name,
                    details={"policy": policy.name, "origin": origin},
                )
            return False, f"Provider '{provider.name}' origin '{origin}' not in allowed origins for '{policy.name}'."
        if allowed_names and name_lower not in allowed_names and origin not in allowed_origins:
            if log_blocked:
                log_audit(
                    db,
                    actor=actor,
                    action="provider_blocked",
                    target=provider.name,
                    details={"policy": policy.name},
                )
            return False, f"Provider '{provider.name}' not permitted by policy '{policy.name}'."

    return True, "Allowed"
