import base64
import hashlib
import os
import secrets
from pathlib import Path
from typing import Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pyotp
from app.config import settings


_ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def get_master_key_bytes() -> bytes:
    """
    Loads the 32-byte master encryption key from the Docker secret file
    (or environment variable during unit testing). If running first-time setup
    and the secret file doesn't exist yet, creates it securely with 0600 permissions.
    """
    if settings.master_key_env:
        raw = settings.master_key_env.strip()
        return hashlib.sha256(raw.encode("utf-8")).digest()

    key_path = Path(settings.master_key_file)
    if key_path.exists():
        try:
            raw = key_path.read_text(encoding="utf-8").strip()
        except PermissionError as exc:
            raise RuntimeError(
                f"Master key file {key_path} exists but this process (uid {os.getuid()}, "
                f"groups {sorted(os.getgroups())}) cannot read it. On the host, run "
                "`chmod 640 secrets/master.key` and set SECRETS_GID in .env to the "
                "output of `id -g`, then `docker compose up -d`."
            ) from exc
        if not raw:
            raise RuntimeError(
                f"Master key file {key_path} is empty. Generate one with "
                "`openssl rand -base64 32 > secrets/master.key`."
            )
        try:
            decoded = base64.urlsafe_b64decode(raw.encode("utf-8"))
            if len(decoded) == 32:
                return decoded
        except Exception:
            pass
        return hashlib.sha256(raw.encode("utf-8")).digest()

    # Local development only: create a persistent key next to the project.
    # Never fall back to a throwaway key, because anything encrypted with it
    # (provider API keys, TOTP secrets) would become unreadable after a restart.
    key_bytes = secrets.token_bytes(32)
    encoded = base64.urlsafe_b64encode(key_bytes).decode("utf-8")
    try:
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_text(encoded, encoding="utf-8")
        os.chmod(key_path, 0o600)
    except OSError as exc:
        raise RuntimeError(
            f"Master key file {key_path} is missing and cannot be created. "
            "Create secrets/master.key with `openssl rand -base64 32 > secrets/master.key` "
            "before starting Prompt Vault."
        ) from exc
    return key_bytes


def encrypt_secret(plaintext: str) -> str:
    """Encrypts a secret string with AES-256-GCM and returns base64(nonce + ciphertext)."""
    if not plaintext:
        return ""
    key = get_master_key_bytes()
    aesgcm = AESGCM(key)
    nonce = secrets.token_bytes(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    payload = nonce + ct
    return base64.urlsafe_b64encode(payload).decode("utf-8")


def decrypt_secret(ciphertext_b64: Optional[str]) -> str:
    """Decrypts a base64(nonce + ciphertext) string encrypted by encrypt_secret."""
    if not ciphertext_b64:
        return ""
    key = get_master_key_bytes()
    aesgcm = AESGCM(key)
    raw = base64.urlsafe_b64decode(ciphertext_b64.encode("utf-8"))
    nonce, ct = raw[:12], raw[12:]
    pt = aesgcm.decrypt(nonce, ct, None)
    return pt.decode("utf-8")


def encrypt_bytes(plaintext: bytes, associated_data: Optional[bytes] = None) -> bytes:
    """Encrypts raw bytes with AES-256-GCM. Returns nonce (12 bytes) + ciphertext + tag."""
    aesgcm = AESGCM(get_master_key_bytes())
    nonce = secrets.token_bytes(12)
    return nonce + aesgcm.encrypt(nonce, plaintext, associated_data)


def decrypt_bytes(payload: bytes, associated_data: Optional[bytes] = None) -> bytes:
    """Decrypts bytes produced by encrypt_bytes. Raises if the data or key is wrong."""
    if len(payload) < 12 + 16:
        raise ValueError("Encrypted payload is too short to be valid.")
    aesgcm = AESGCM(get_master_key_bytes())
    return aesgcm.decrypt(payload[:12], payload[12:], associated_data)


def mask_api_key(api_key: Optional[str]) -> Optional[str]:
    """Masks an API key so the frontend only ever sees e.g. sk-...a1b2."""
    if not api_key:
        return None
    cleaned = api_key.strip()
    if len(cleaned) <= 8:
        return "****"
    prefix = cleaned[:3] if not cleaned.startswith("sk-") else "sk-"
    suffix = cleaned[-4:]
    return f"{prefix}...{suffix}"


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def get_totp_provisioning_uri(email: str, secret: str) -> str:
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=email, issuer_name="Prompt Vault")


def verify_totp_code(secret: str, code: str) -> bool:
    if not secret or not code:
        return False
    totp = pyotp.TOTP(secret)
    return totp.verify(code.strip(), valid_window=1)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_session_token() -> tuple[str, str, str]:
    """Returns (raw_token, token_hash, csrf_token)."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    csrf_token = secrets.token_urlsafe(32)
    return raw_token, token_hash, csrf_token


def generate_pat_token() -> tuple[str, str, str]:
    """Generates a Personal Access Token: returns (raw_token, token_hash, prefix)."""
    raw = f"pv_pat_{secrets.token_urlsafe(32)}"
    return raw, hash_token(raw), raw[:12]
