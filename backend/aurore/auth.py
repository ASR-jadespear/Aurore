from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import os
from typing import Annotated, Literal
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, Header, HTTPException
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import core_models as cm

RoleCode = Literal["patient", "doctor", "admin"]

_PASSWORD_HASHER = PasswordHasher()
_DEFAULT_DEV_SECRET = "aurore-local-academic-jwt-secret-change-in-prod-2026"
_TOKEN_TTL_MINUTES = 60 * 12


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: UUID
    email: str
    role: RoleCode


def jwt_secret() -> str:
    return os.getenv("AURORE_JWT_SECRET", "").strip() or _DEFAULT_DEV_SECRET


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(user_id: UUID, email: str, role: RoleCode) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=_TOKEN_TTL_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> AuthenticatedUser:
    try:
        payload = jwt.decode(token, jwt_secret(), algorithms=["HS256"])
        user_id = UUID(str(payload["sub"]))
        email = str(payload["email"])
        role = payload["role"]
        if role not in ("patient", "doctor", "admin"):
            raise ValueError("Invalid role")
        return AuthenticatedUser(user_id=user_id, email=email, role=role)
    except Exception as exc:
        raise HTTPException(401, "Invalid or expired access token") from exc


def require_authenticated_user(
    authorization: Annotated[str | None, Header()] = None,
) -> AuthenticatedUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer authentication token required")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Bearer authentication token required")
    return decode_access_token(token)


def require_role(*allowed_roles: RoleCode):
    def dependency(user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)]) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            raise HTTPException(403, f"Role '{user.role}' is not permitted for this resource")
        return user

    return dependency


def load_active_account(db: Session, email: str) -> cm.UserAccount | None:
    return db.scalar(
        select(cm.UserAccount).where(
            cm.UserAccount.email == email.strip().lower(),
            cm.UserAccount.status == "active",
        )
    )
