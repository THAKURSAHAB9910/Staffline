import base64
import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import EmploymentStatus, RevokedToken, StaffProfile, StaffRole

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode('ascii')}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_b64, hash_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(hash_b64.encode("ascii"))
        derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_access_token(staff: StaffProfile) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(staff.id),
        "jti": uuid4().hex,
        "token_type": "access",
        "email": staff.work_email,
        "role": staff.role.value,
        "department": staff.department,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> StaffProfile:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    payload = decode_access_token(credentials.credentials)
    if payload.get("token_type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )
    jti = payload.get("jti")
    if jti and db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti)) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has been revoked.",
        )
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )
    staff = db.get(StaffProfile, int(sub))
    if staff is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated staff profile no longer exists.",
        )
    if staff.employment_status in {EmploymentStatus.SUSPENDED, EmploymentStatus.TERMINATED}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or terminated.",
        )
    return staff


def require_roles(*allowed_roles: StaffRole):
    def _checker(current_user: StaffProfile = Depends(get_current_user)) -> StaffProfile:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return _checker


def _same_department(dept_a: str, dept_b: str) -> bool:
    return dept_a.strip().casefold() == dept_b.strip().casefold()


def can_view_staff_profile(actor: StaffProfile, target: StaffProfile) -> bool:
    if actor.role == StaffRole.ADMIN:
        return True
    if actor.id == target.id:
        return True
    if actor.role == StaffRole.MANAGER and _same_department(actor.department, target.department):
        return True
    return False


def assert_can_view_staff(actor: StaffProfile, target: StaffProfile) -> None:
    if not can_view_staff_profile(actor, target):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this staff profile.",
        )


def assert_can_review_credential(actor: StaffProfile, target_staff: StaffProfile) -> None:
    if actor.role == StaffRole.STAFF:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff members cannot review or verify credentials.",
        )
    if actor.id == target_staff.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot review or verify your own credential.",
        )
    if actor.role == StaffRole.MANAGER and not _same_department(
        actor.department, target_staff.department
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Managers can only review credentials for staff in their own department.",
        )
