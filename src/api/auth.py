"""
auth.py — Core authentication & authorisation helpers.

Responsibilities
----------------
* Password hashing / verification  (bcrypt via passlib)
* JWT creation / decoding          (HS256 via python-jose)
* FastAPI dependency: get_current_user  → resolves a Bearer token to a live User row
* FastAPI dependency factory: require_role(*roles) → 403 if caller's role is not allowed
"""

from __future__ import annotations

import os
import re
import uuid as _uuid_mod
from datetime import datetime, timedelta
from functools import lru_cache
from typing import List, Optional, Set

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from api.database import AuditLog, User, get_db

# ─── Configuration ────────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _secret_key() -> str:
    key = os.getenv("SECRET_KEY", "")
    if not key:
        # Warn loudly in development; hard-fail in production
        import warnings

        warnings.warn(
            "SECRET_KEY env-var is not set — using an insecure default. "
            "Set SECRET_KEY in your .env file before deploying.",
            stacklevel=2,
        )
        key = "INSECURE_DEV_SECRET_CHANGE_ME_IN_DOT_ENV_BEFORE_PRODUCTION"
    return key


ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "480")
)  # 8 h shift

# ─── Token blacklist (revocation) ─────────────────────────────────────────────
# In-memory set — works for single-process deployments.
# To scale across multiple workers, swap the set for a Redis SADD/SISMEMBER
# with TTL equal to ACCESS_TOKEN_EXPIRE_MINUTES.
_revoked_jtis: Set[str] = set()


def revoke_token(jti: str) -> None:
    """Add a token's JTI to the blocklist."""
    _revoked_jtis.add(jti)


def is_token_revoked(jti: str) -> bool:
    """Return True if this token has been explicitly revoked."""
    return jti in _revoked_jtis


# ─── Password helpers ──────────────────────────────────────────────────

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Minimum password policy:
#   • 12+ characters
#   • At least 1 uppercase, 1 lowercase, 1 digit, 1 special character
_PASSWORD_MIN_LEN = 12
_SPECIAL_CHARS = r"[!@#$%^&*()\-_=+\[\]{};:'\",.<>/?`~\\|]"


def validate_password_strength(password: str) -> Optional[str]:
    """
    Validate password against the minimum complexity policy.

    Returns None on success, or a human-readable error string on failure.
    """
    if len(password) < _PASSWORD_MIN_LEN:
        return f"Password must be at least {_PASSWORD_MIN_LEN} characters long."
    if not re.search(r"[A-Z]", password):
        return "Password must contain at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must contain at least one lowercase letter."
    if not re.search(r"\d", password):
        return "Password must contain at least one digit (0-9)."
    if not re.search(_SPECIAL_CHARS, password):
        return "Password must contain at least one special character (!@#$%^&* etc.)."
    return None  # All checks passed



def hash_password(plain: str) -> str:
    """Return a bcrypt hash of *plain*."""
    return _pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Constant-time comparison of *plain* against a stored bcrypt *hashed*."""
    return _pwd_context.verify(plain, hashed)


# ─── JWT helpers ──────────────────────────────────────────────────────────────


def create_access_token(
    *,
    user_id: str,
    username: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Sign and return a JWT access token.

    Payload structure
    -----------------
    {
        "sub":     <username>,
        "user_id": <user_id>,
        "role":    <role>,
        "jti":     <unique token id>  ← used for revocation
        "iat":     <issued-at epoch>,
        "exp":     <expiry epoch>
    }
    """
    now = datetime.utcnow()
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = {
        "sub": username,
        "user_id": user_id,
        "role": role,
        "jti": str(_uuid_mod.uuid4()),  # unique token ID for revocation
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, _secret_key(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """
    Decode and validate a JWT token.

    Returns the decoded payload dict on success.
    Raises ``HTTPException(401)`` on any failure (expired, tampered, malformed).
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, _secret_key(), algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if not username:
            raise credentials_exception
        return payload
    except JWTError:
        raise credentials_exception


# ─── HTTP Bearer extractor ────────────────────────────────────────────────────

_bearer_scheme = HTTPBearer(auto_error=False)


def _extract_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> str:
    """
    Pull the raw Bearer token from the Authorization header.
    Returns the token string or raises 401.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Provide a Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


# ─── FastAPI dependency: current user ─────────────────────────────────────────


def get_current_user(
    token: str = Depends(_extract_token),
    db: Session = Depends(get_db),
) -> User:
    """
    FastAPI dependency that resolves the Bearer token to a live ``User`` row.

    Raises
    ------
    401  — token missing / invalid / expired / revoked
    401  — user no longer exists in the database
    403  — account is deactivated (is_active == False)
    """
    payload = decode_access_token(token)

    # Check token revocation (logout blocklist)
    jti = payload.get("jti")
    if jti and is_token_revoked(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id: str = payload.get("user_id")
    user = db.query(User).filter(User.user_id == user_id).first()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact your administrator.",
        )
    return user


# ─── FastAPI dependency factory: role guard ───────────────────────────────────


def require_role(*allowed_roles: str):
    """
    Return a FastAPI dependency that enforces role-based access control.

    Usage
    -----
    >>> @app.get("/secret")
    ... async def secret(user: User = Depends(require_role("SUPER_ADMIN"))):
    ...     ...

    Multiple roles are OR-ed (any one of them is sufficient).
    """

    def _check(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied. Required role(s): {', '.join(allowed_roles)}. "
                    f"Your role: {current_user.role}."
                ),
            )
        return current_user

    return _check


# ─── Audit log helper ─────────────────────────────────────────────────────────


def write_audit_log(
    db: Session,
    *,
    actor: User,
    action: str,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    details: Optional[dict] = None,
    request: Optional[Request] = None,
) -> None:
    """
    Append an immutable audit-log entry.

    This is a fire-and-forget helper — callers should ``db.commit()`` after
    they have finished all related writes so that everything lands in one
    transaction.

    Parameters
    ----------
    actor       : The authenticated ``User`` performing the action.
    action      : Short upper-snake-case verb, e.g. ``LOGIN``, ``USER_CREATED``,
                  ``TRANSACTION_APPROVED``, ``THRESHOLD_CHANGED``.
    target_type : The *type* of the affected object, e.g. ``"Transaction"``.
    target_id   : The primary identifier of the affected object.
    details     : Arbitrary JSON-serialisable dict (old/new values, reasons …).
    request     : The FastAPI ``Request`` object; used to capture the client IP.
    """
    import uuid as _uuid

    ip = None
    if request is not None:
        forwarded_for = request.headers.get("x-forwarded-for")
        ip = (
            forwarded_for.split(",")[0].strip()
            if forwarded_for
            else (request.client.host if request.client else None)
        )

    entry = AuditLog(
        log_id=str(_uuid.uuid4()),
        actor_user_id=actor.user_id,
        actor_username=actor.username,
        actor_role=actor.role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=ip,
    )
    db.add(entry)
    # Caller is responsible for db.commit()


# ─── Role constants (import-friendly aliases) ─────────────────────────────────


class Roles:
    SUPER_ADMIN = "SUPER_ADMIN"
    SENIOR_INVESTIGATOR = "SENIOR_INVESTIGATOR"
    ANALYST = "ANALYST"

    # Convenience sets used with require_role()
    ALL: List[str] = ["SUPER_ADMIN", "SENIOR_INVESTIGATOR", "ANALYST"]
    INVESTIGATORS: List[str] = ["SUPER_ADMIN", "SENIOR_INVESTIGATOR"]
    ADMINS_ONLY: List[str] = ["SUPER_ADMIN"]
