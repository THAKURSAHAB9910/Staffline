import enum
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class StaffRole(enum.StrEnum):
    STAFF = "STAFF"
    MANAGER = "MANAGER"
    ADMIN = "ADMIN"


class EmploymentStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    ON_LEAVE = "ON_LEAVE"
    SUSPENDED = "SUSPENDED"
    TERMINATED = "TERMINATED"


class CredentialStatus(enum.StrEnum):
    PENDING = "PENDING"
    UNDER_REVIEW = "UNDER_REVIEW"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class StaffProfile(Base):
    __tablename__ = "staff_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    work_email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    job_role: Mapped[str] = mapped_column(String(100), nullable=False)
    employment_status: Mapped[EmploymentStatus] = mapped_column(
        Enum(EmploymentStatus, native_enum=False, length=32),
        nullable=False,
        default=EmploymentStatus.ACTIVE,
    )
    role: Mapped[StaffRole] = mapped_column(
        Enum(StaffRole, native_enum=False, length=32),
        nullable=False,
        default=StaffRole.STAFF,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    credentials: Mapped[list["StaffCredential"]] = relationship(
        "StaffCredential",
        back_populates="staff",
        foreign_keys="StaffCredential.staff_id",
        cascade="all, delete-orphan",
    )


class CredentialType(Base):
    __tablename__ = "credential_types"
    __table_args__ = (
        CheckConstraint(
            "validity_period_days IS NULL OR validity_period_days > 0",
            name="ck_credential_type_validity_positive",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    requires_verification: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_required_for_readiness: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    validity_period_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requires_expiry_date: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    staff_credentials: Mapped[list["StaffCredential"]] = relationship(
        "StaffCredential", back_populates="credential_type"
    )


class StaffCredential(Base):
    __tablename__ = "staff_credentials"
    __table_args__ = (
        CheckConstraint(
            "expiry_date IS NULL OR expiry_date >= issue_date",
            name="ck_staff_credential_expiry_after_issue",
        ),
        CheckConstraint(
            "source_document_size_bytes IS NULL OR source_document_size_bytes >= 0",
            name="ck_staff_credential_doc_size_nonneg",
        ),
        Index(
            "uq_active_staff_credential",
            "staff_id",
            "credential_type_id",
            unique=True,
            sqlite_where=text("verification_status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED')"),
            postgresql_where=text("verification_status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    credential_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("credential_types.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    submission_status: Mapped[str] = mapped_column(String(32), nullable=False, default="SUBMITTED")
    verification_status: Mapped[CredentialStatus] = mapped_column(
        Enum(CredentialStatus, native_enum=False, length=32),
        nullable=False,
        default=CredentialStatus.PENDING,
        index=True,
    )
    verified_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_document_original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_document_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_document_content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_document_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_document_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    staff: Mapped[StaffProfile] = relationship(
        "StaffProfile", back_populates="credentials", foreign_keys=[staff_id]
    )
    verified_by: Mapped[StaffProfile | None] = relationship(
        "StaffProfile", foreign_keys=[verified_by_id]
    )
    credential_type: Mapped[CredentialType] = relationship(
        "CredentialType", back_populates="staff_credentials"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    staff_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=True, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
