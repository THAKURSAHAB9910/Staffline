from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EmploymentStatus, RevokedToken, StaffProfile
from app.schemas import LoginRequest, StaffSummary, TokenResponse
from app.security import (
    bearer_scheme,
    create_access_token,
    decode_access_token,
    get_current_user,
    verify_password,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.work_email.strip().lower()
    staff = db.scalar(select(StaffProfile).where(StaffProfile.work_email == email))
    if staff is None or not verify_password(payload.password, staff.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid work email or password.",
        )
    if staff.employment_status in {EmploymentStatus.SUSPENDED, EmploymentStatus.TERMINATED}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or terminated.",
        )
    token = create_access_token(staff)
    return TokenResponse(access_token=token, user=StaffSummary.model_validate(staff))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    if credentials and credentials.credentials:
        payload = decode_access_token(credentials.credentials)
        jti = payload.get("jti")
        exp = payload.get("exp")
        if jti and db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti)) is None:
            expires_at = (
                datetime.fromtimestamp(exp, tz=UTC)
                if isinstance(exp, (int, float))
                else datetime.now(UTC)
            )
            db.add(RevokedToken(jti=jti, staff_id=current_user.id, expires_at=expires_at))
            record_audit_event(
                db,
                actor=current_user,
                action="AUTH_LOGOUT",
                entity_type="staff_profile",
                entity_id=current_user.id,
                summary=f"Revoked session token for {current_user.staff_code}.",
            )
            db.commit()


@router.get("/me", response_model=StaffSummary)
def get_me(current_user: StaffProfile = Depends(get_current_user)) -> StaffSummary:
    return StaffSummary.model_validate(current_user)
