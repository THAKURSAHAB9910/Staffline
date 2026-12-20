import hashlib
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EmploymentStatus, LoginRateLimit, RevokedToken, StaffProfile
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

_RATE_WINDOW_SECONDS = 60
_MAX_FAILED_ATTEMPTS = 15


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _compute_rate_key(client_ip: str, email: str) -> str:
    return hashlib.sha256(f"{client_ip}:{email}".encode()).hexdigest()


def clear_login_rate_limits(db: Session | None = None) -> None:
    if db is not None:
        db.execute(delete(LoginRateLimit))
        db.commit()


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.work_email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = _compute_rate_key(client_ip, email)
    now = datetime.now(UTC)

    try:
        db.execute(delete(LoginRateLimit).where(LoginRateLimit.expires_at < now))
        stmt = select(LoginRateLimit).where(LoginRateLimit.rate_key == rate_key)
        if db.bind is not None and db.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update(of=LoginRateLimit)
        rate_row = db.scalar(stmt)
        if (
            rate_row is not None
            and _ensure_utc(rate_row.expires_at) > now
            and rate_row.failure_count >= _MAX_FAILED_ATTEMPTS
        ):
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed login attempts. Please wait 60 seconds and try again.",
            )
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication rate-limit protection is temporarily unavailable.",
        ) from exc

    staff = db.scalar(select(StaffProfile).where(StaffProfile.work_email == email))
    if staff is None or not verify_password(payload.password, staff.password_hash):
        try:
            expires_at = now + timedelta(seconds=_RATE_WINDOW_SECONDS)
            if rate_row is None or _ensure_utc(rate_row.expires_at) <= now:
                if rate_row is not None:
                    rate_row.failure_count = 1
                    rate_row.window_started_at = now
                    rate_row.expires_at = expires_at
                else:
                    db.add(
                        LoginRateLimit(
                            rate_key=rate_key,
                            failure_count=1,
                            window_started_at=now,
                            expires_at=expires_at,
                        )
                    )
            else:
                rate_row.failure_count += 1
            db.commit()
        except IntegrityError:
            db.rollback()
            stmt2 = select(LoginRateLimit).where(LoginRateLimit.rate_key == rate_key)
            if db.bind is not None and db.bind.dialect.name != "sqlite":
                stmt2 = stmt2.with_for_update(of=LoginRateLimit)
            existing = db.scalar(stmt2)
            if existing is not None:
                existing.failure_count += 1
                db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication rate-limit protection is temporarily unavailable.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid work email or password.",
        )

    if staff.employment_status in {EmploymentStatus.SUSPENDED, EmploymentStatus.TERMINATED}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or terminated.",
        )

    if rate_row is not None:
        db.delete(rate_row)
        db.commit()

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
