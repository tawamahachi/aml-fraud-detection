"""
auth_routes.py — All /auth/* endpoints.

Router is mounted in main.py:
    app.include_router(auth_router, prefix="/auth", tags=["Authentication"])

Endpoints
---------
Public
    POST  /auth/login                  → TokenResponse
    GET   /auth/login                  → login.html (browser-friendly redirect target)

Any authenticated user
    POST  /auth/logout                 → audit-log entry, client drops token
    GET   /auth/me                     → UserResponse
    PUT   /auth/me/password            → 200 OK

SUPER_ADMIN only
    GET   /auth/users                  → List[UserResponse]
    POST  /auth/users                  → UserResponse  (create user)
    GET   /auth/users/{user_id}        → UserResponse
    PUT   /auth/users/{user_id}        → UserResponse  (update role / status)
    DELETE /auth/users/{user_id}       → 200 OK        (soft-delete → is_active=False)
    GET   /auth/audit-logs             → List[AuditLogResponse]
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from slowapi import Limiter
from slowapi.util import get_remote_address

# Module-level limiter (same key function used in main.py)
_limiter = Limiter(key_func=get_remote_address)

from api.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    Roles,
    create_access_token,
    decode_access_token,
    get_current_user,
    hash_password,
    require_role,
    revoke_token,
    validate_password_strength,
    verify_password,
    write_audit_log,
)
from api.database import AuditLog, User, get_db
from api.models import (
    AuditLogResponse,
    ChangePasswordRequest,
    CreateUserRequest,
    TokenResponse,
    UpdateUserRequest,
    UserLoginRequest,
    UserResponse,
)

auth_router = APIRouter()


# ─── Helper ───────────────────────────────────────────────────────────────────


def _user_to_response(user: User) -> UserResponse:
    return UserResponse(
        user_id=user.user_id,
        username=user.username,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        created_by=user.created_by,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


# ─── Public: serve login page ─────────────────────────────────────────────────


@auth_router.get("/login", response_class=HTMLResponse, include_in_schema=False)
async def serve_login_page():
    """Serve the HTML login page at GET /auth/login."""
    login_path = Path(__file__).parent / "login.html"
    if not login_path.exists():
        raise HTTPException(status_code=404, detail="Login page not found.")
    return login_path.read_text(encoding="utf-8")


# ─── Public: login ────────────────────────────────────────────────────────────


@auth_router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and receive a JWT access token",
)
@_limiter.limit("10/minute")   # brute-force protection
async def login(
    body: UserLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Validate username + password and return a signed JWT.

    - The token must be sent as ``Authorization: Bearer <token>`` on every
      subsequent request.
    - Token lifetime defaults to 480 minutes (8-hour analyst shift).
    - A ``must_change_password`` flag is included in the response so the
      front-end can prompt the user to set a new password before continuing.
    """
    # --- look up the user -------------------------------------------------
    user: Optional[User] = db.query(User).filter(User.username == body.username).first()

    # Deliberate: same error for unknown username AND wrong password to
    # prevent username enumeration attacks.
    if user is None or not verify_password(body.password, user.hashed_password):
        # Still audit the failed attempt (no actor — use a sentinel value)
        failed_log = AuditLog(
            log_id=str(uuid.uuid4()),
            actor_user_id="UNKNOWN",
            actor_username=body.username,
            actor_role="UNKNOWN",
            action="LOGIN_FAILED",
            target_type="User",
            target_id=None,
            details={"reason": "Invalid credentials"},
            ip_address=(
                request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                or (request.client.host if request.client else None)
            ),
        )
        db.add(failed_log)
        db.commit()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact your administrator.",
        )

    # --- issue token -------------------------------------------------------
    expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        user_id=user.user_id,
        username=user.username,
        role=user.role,
        expires_delta=expires_delta,
    )

    # --- update last_login_at & audit log ----------------------------------
    user.last_login_at = datetime.utcnow()
    write_audit_log(
        db,
        actor=user,
        action="LOGIN",
        target_type="User",
        target_id=user.user_id,
        details={"role": user.role},
        request=request,
    )
    db.commit()

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=int(expires_delta.total_seconds()),
        role=user.role,
        username=user.username,
        user_id=user.user_id,
        must_change_password=user.must_change_password,
    )


# ─── Authenticated: logout ────────────────────────────────────────────────────


@auth_router.post(
    "/logout",
    summary="Logout — revoke token and record audit entry",
)
async def logout(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Server-side logout:
    1. Decodes the Bearer token to extract its ``jti``.
    2. Adds the ``jti`` to the in-memory revocation blocklist.
    3. Writes an audit-log entry.

    The token is immediately invalid for subsequent requests —
    even before its natural expiry.
    """
    # Extract and revoke the token's JTI
    raw_token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if raw_token:
        try:
            payload = decode_access_token(raw_token)
            jti = payload.get("jti")
            if jti:
                revoke_token(jti)
        except Exception:
            pass  # Even if decode fails, proceed with audit log

    write_audit_log(
        db,
        actor=current_user,
        action="LOGOUT",
        target_type="User",
        target_id=current_user.user_id,
        request=request,
    )
    db.commit()
    return {
        "message": f"Goodbye, {current_user.username}. Token has been revoked."
    }


# ─── Authenticated: own profile ───────────────────────────────────────────────


@auth_router.get(
    "/me",
    response_model=UserResponse,
    summary="Return the currently authenticated user's profile",
)
async def get_me(current_user: User = Depends(get_current_user)):
    return _user_to_response(current_user)


@auth_router.put(
    "/me/password",
    summary="Change own password (requires current password for verification)",
)
async def change_my_password(
    body: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Change the calling user's own password.

    * ``current_password`` is verified before accepting the change.
    * New password must meet the complexity policy (12+ chars, upper, lower, digit, special).
    * After a successful change ``must_change_password`` is cleared.
    """
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    if body.current_password == body.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password.",
        )

    # Enforce complexity policy
    strength_error = validate_password_strength(body.new_password)
    if strength_error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=strength_error,
        )

    current_user.hashed_password = hash_password(body.new_password)
    current_user.must_change_password = False
    current_user.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action="PASSWORD_CHANGED",
        target_type="User",
        target_id=current_user.user_id,
        request=request,
    )
    db.commit()

    return {"message": "Password updated successfully."}


# ─── SUPER_ADMIN: user management ────────────────────────────────────────────


@auth_router.get(
    "/users",
    response_model=List[UserResponse],
    summary="[SUPER_ADMIN] List all system users",
)
async def list_users(
    include_inactive: bool = Query(False, description="Include deactivated accounts"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(Roles.SUPER_ADMIN)),
):
    query = db.query(User)
    if not include_inactive:
        query = query.filter(User.is_active == True)
    users = query.order_by(User.created_at.asc()).all()
    return [_user_to_response(u) for u in users]


@auth_router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[SUPER_ADMIN] Create a new user account",
)
async def create_user(
    body: CreateUserRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(Roles.SUPER_ADMIN)),
):
    """
    Create a new user.

    * Username and e-mail must be unique across the system.
    * The new account has ``must_change_password=True`` so the user is
      forced to set their own password on first login.
    * Only a SUPER_ADMIN can create another SUPER_ADMIN.
    """
    # Uniqueness checks
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{body.username}' is already taken.",
        )
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"E-mail '{body.email}' is already registered.",
        )

    new_user = User(
        user_id="USR-" + uuid.uuid4().hex[:12].upper(),
        username=body.username,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=body.role,
        is_active=True,
        must_change_password=True,
        created_by=current_user.user_id,
    )
    db.add(new_user)

    write_audit_log(
        db,
        actor=current_user,
        action="USER_CREATED",
        target_type="User",
        target_id=new_user.user_id,
        details={
            "username": body.username,
            "email": body.email,
            "role": body.role,
        },
        request=request,
    )
    db.commit()
    db.refresh(new_user)

    return _user_to_response(new_user)


@auth_router.get(
    "/users/{user_id}",
    response_model=UserResponse,
    summary="[SUPER_ADMIN] Get a specific user by user_id",
)
async def get_user(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(Roles.SUPER_ADMIN)),
):
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")
    return _user_to_response(user)


@auth_router.put(
    "/users/{user_id}",
    response_model=UserResponse,
    summary="[SUPER_ADMIN] Update a user's role, email, or active status",
)
async def update_user(
    user_id: str,
    body: UpdateUserRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(Roles.SUPER_ADMIN)),
):
    """
    Update a user's profile fields.

    * An admin cannot demote or deactivate their own account via this endpoint.
    * At least one field must be provided.
    """
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")

    # Guard: admin cannot modify their own account through this endpoint
    # (they use PUT /auth/me/password for their own changes)
    if user_id == current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot modify your own account through this endpoint. "
            "Use PUT /auth/me/password to change your password.",
        )

    if body.email is None and body.role is None and body.is_active is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide at least one field to update: email, role, or is_active.",
        )

    changes: dict = {}

    if body.email is not None and body.email != user.email:
        # Check uniqueness
        if (
            db.query(User)
            .filter(User.email == body.email, User.user_id != user_id)
            .first()
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"E-mail '{body.email}' is already registered.",
            )
        changes["email"] = {"old": user.email, "new": body.email}
        user.email = body.email

    if body.role is not None and body.role != user.role:
        changes["role"] = {"old": user.role, "new": body.role}
        user.role = body.role

    if body.is_active is not None and body.is_active != user.is_active:
        changes["is_active"] = {"old": user.is_active, "new": body.is_active}
        user.is_active = body.is_active

    if not changes:
        # Nothing actually changed — return current state without writing
        return _user_to_response(user)

    user.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action="USER_UPDATED",
        target_type="User",
        target_id=user_id,
        details={"changes": changes},
        request=request,
    )
    db.commit()
    db.refresh(user)

    return _user_to_response(user)


@auth_router.delete(
    "/users/{user_id}",
    summary="[SUPER_ADMIN] Soft-delete (deactivate) a user account",
)
async def delete_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(Roles.SUPER_ADMIN)),
):
    """
    Soft-delete a user by setting ``is_active = False``.

    * Hard-deletion is intentionally not supported — the account must be
      preserved for audit-trail integrity.
    * An admin cannot delete their own account.
    """
    if user_id == current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own account.",
        )

    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")

    if not user.is_active:
        return {"message": f"User '{user.username}' is already deactivated."}

    user.is_active = False
    user.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action="USER_DEACTIVATED",
        target_type="User",
        target_id=user_id,
        details={"username": user.username, "role": user.role},
        request=request,
    )
    db.commit()

    return {"message": f"User '{user.username}' has been deactivated."}


# ─── SUPER_ADMIN: audit logs ──────────────────────────────────────────────────


@auth_router.get(
    "/audit-logs",
    response_model=List[AuditLogResponse],
    summary="[SUPER_ADMIN] Retrieve the system audit log",
)
async def get_audit_logs(
    action: Optional[str] = Query(None, description="Filter by action, e.g. LOGIN"),
    actor_username: Optional[str] = Query(None, description="Filter by actor username"),
    target_type: Optional[str] = Query(None, description="Filter by target type"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(Roles.SUPER_ADMIN)),
):
    """
    Return audit-log entries in reverse-chronological order.

    Supports filtering by ``action``, ``actor_username``, and ``target_type``.
    Results are paginated via ``limit`` / ``offset``.
    """
    query = db.query(AuditLog)

    if action:
        query = query.filter(AuditLog.action == action.upper())
    if actor_username:
        query = query.filter(AuditLog.actor_username == actor_username)
    if target_type:
        query = query.filter(AuditLog.target_type == target_type)

    logs = query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()

    return [
        AuditLogResponse(
            log_id=log.log_id,
            actor_user_id=log.actor_user_id,
            actor_username=log.actor_username,
            actor_role=log.actor_role,
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            details=log.details,
            ip_address=log.ip_address,
            created_at=log.created_at,
        )
        for log in logs
    ]
