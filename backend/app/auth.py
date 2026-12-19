"""Authentication helpers: salted scrypt password hashing and standard HS256 JWT."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request

from .database import db_session

# Secret key from backend .env (persists a local secret file if unset so reloads keep sessions valid)
_EPHEMERAL_SECRET = secrets.token_urlsafe(32)
_CACHED_LOCAL_SECRET: Optional[str] = None


def _get_jwt_secret() -> str:
    global _CACHED_LOCAL_SECRET
    env_secret = (os.getenv("JWT_SECRET_KEY") or "").strip()
    if env_secret:
        return env_secret
    if _CACHED_LOCAL_SECRET:
        return _CACHED_LOCAL_SECRET
    try:
        from .config import PROJECT_ROOT

        secret_file = PROJECT_ROOT / "backend" / ".jwt_secret"
        if secret_file.exists():
            saved = secret_file.read_text(encoding="utf-8").strip()
            if len(saved) >= 16:
                _CACHED_LOCAL_SECRET = saved
                return saved
        generated = secrets.token_urlsafe(32)
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        secret_file.write_text(generated, encoding="utf-8")
        _CACHED_LOCAL_SECRET = generated
        return generated
    except Exception:
        return _EPHEMERAL_SECRET


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_b64, dk_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(user_id: str, role: str, name: str, ttl_seconds: int = 86400 * 30) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "role": role,
        "name": name,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Invalid authentication token.")
    h_b64, p_b64, s_b64 = parts
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = hmac.new(_get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(s_b64)
    except Exception:
        raise HTTPException(status_code=401, detail="Malformed authentication token.")
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid token signature.")
    try:
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=401, detail="Malformed token payload.")
    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    return payload


def _extract_bearer(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def get_optional_user(request: Request) -> Optional[dict[str, Any]]:
    token = _extract_bearer(request)
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        with db_session() as conn:
            row = conn.execute(
                "SELECT id, name, mobile, email, role, created_at FROM users WHERE id = ?",
                (payload.get("sub"),),
            ).fetchone()
            return dict(row) if row else None
    except HTTPException:
        return None


def get_current_user(request: Request) -> dict[str, Any]:
    token = _extract_bearer(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")
    payload = decode_access_token(token)
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, name, mobile, email, role, created_at FROM users WHERE id = ?",
            (payload.get("sub"),),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="User account no longer exists.")
    return dict(row)


def require_admin(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin officer access required. Citizens cannot perform this action.",
        )
    return user
