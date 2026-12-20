import enum
import json
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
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


class PortableVector(TypeDecorator):
    """Stores embeddings as pgvector Vector(N) on PostgreSQL and JSON Text on SQLite."""

    impl = Text
    cache_ok = True
    comparator_factory = Vector.comparator_factory

    def __init__(self, dimensions: int = 64):
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dimensions))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            return value
        return json.dumps(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return json.loads(value)
        return list(value)


class PolicyVisibilityScope(enum.StrEnum):
    ALL_STAFF = "ALL_STAFF"
    DEPARTMENT = "DEPARTMENT"
    MANAGERS_ONLY = "MANAGERS_ONLY"
    ADMIN_ONLY = "ADMIN_ONLY"


class PolicySourceType(enum.StrEnum):
    PUBLIC_ATTRIBUTION = "PUBLIC_ATTRIBUTION"
    INTERNAL_IMPORTED = "INTERNAL_IMPORTED"
    SYNTHETIC_SAMPLE = "SYNTHETIC_SAMPLE"


class PolicyVersionStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class PolicyProcessingStatus(enum.StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class PolicyDocument(Base):
    __tablename__ = "policy_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    visibility_scope: Mapped[PolicyVisibilityScope] = mapped_column(
        Enum(PolicyVisibilityScope, native_enum=False, length=32),
        nullable=False,
        default=PolicyVisibilityScope.ALL_STAFF,
        index=True,
    )
    department: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    source_type: Mapped[PolicySourceType] = mapped_column(
        Enum(PolicySourceType, native_enum=False, length=32),
        nullable=False,
        default=PolicySourceType.SYNTHETIC_SAMPLE,
    )
    source_attribution: Mapped[str | None] = mapped_column(String(500), nullable=True)
    license_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    versions: Mapped[list["PolicyVersion"]] = relationship(
        "PolicyVersion", back_populates="document", cascade="all, delete-orphan"
    )


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_policy_version_number_positive"),
        UniqueConstraint("document_id", "version_number", name="uq_policy_document_version"),
        Index(
            "uq_active_policy_version",
            "document_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("policy_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PolicyVersionStatus] = mapped_column(
        Enum(PolicyVersionStatus, native_enum=False, length=32),
        nullable=False,
        default=PolicyVersionStatus.ACTIVE,
        index=True,
    )
    processing_status: Mapped[PolicyProcessingStatus] = mapped_column(
        Enum(PolicyProcessingStatus, native_enum=False, length=32),
        nullable=False,
        default=PolicyProcessingStatus.PENDING,
        index=True,
    )
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_document_original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_document_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_document_content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_document_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_document_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    document: Mapped[PolicyDocument] = relationship("PolicyDocument", back_populates="versions")
    chunks: Mapped[list["PolicyChunk"]] = relationship(
        "PolicyChunk", back_populates="version", cascade="all, delete-orphan"
    )


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"
    __table_args__ = (
        UniqueConstraint("version_id", "chunk_index", name="uq_policy_version_chunk_idx"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("policy_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    section_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    has_injection_signal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    embedding: Mapped[list[float] | None] = mapped_column(PortableVector(64), nullable=True)
    embedding_semantic: Mapped[list[float] | None] = mapped_column(
        PortableVector(384), nullable=True
    )
    embedding_data: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    version: Mapped[PolicyVersion] = relationship("PolicyVersion", back_populates="chunks")


class ShiftStatus(enum.StrEnum):
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class RequestDecisionStatus(enum.StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class TimesheetStatus(enum.StrEnum):
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class Shift(Base):
    __tablename__ = "shifts"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_shift_end_after_start"),
        CheckConstraint("break_minutes >= 0", name="ck_shift_break_nonneg"),
        Index("ix_shifts_staff_window", "staff_id", "start_at", "end_at"),
        Index("ix_shifts_dept_date", "department", "shift_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    role_title: Mapped[str] = mapped_column(String(100), nullable=False)
    shift_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[ShiftStatus] = mapped_column(
        Enum(ShiftStatus, native_enum=False, length=32),
        nullable=False,
        default=ShiftStatus.SCHEDULED,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    staff: Mapped[StaffProfile] = relationship("StaffProfile", foreign_keys=[staff_id])


class ShiftChangeRequest(Base):
    __tablename__ = "shift_change_requests"
    __table_args__ = (
        Index(
            "uq_pending_shift_change",
            "shift_id",
            unique=True,
            sqlite_where=text("status = 'PENDING'"),
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shift_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("shifts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requester_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    proposed_replacement_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[RequestDecisionStatus] = mapped_column(
        Enum(RequestDecisionStatus, native_enum=False, length=32),
        nullable=False,
        default=RequestDecisionStatus.PENDING,
        index=True,
    )
    reviewed_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    shift: Mapped[Shift] = relationship("Shift", foreign_keys=[shift_id])
    requester: Mapped[StaffProfile] = relationship("StaffProfile", foreign_keys=[requester_id])
    proposed_replacement: Mapped[StaffProfile | None] = relationship(
        "StaffProfile", foreign_keys=[proposed_replacement_id]
    )
    reviewed_by: Mapped[StaffProfile | None] = relationship(
        "StaffProfile", foreign_keys=[reviewed_by_id]
    )


class LeaveType(Base):
    __tablename__ = "leave_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    requires_document: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class LeaveEntitlement(Base):
    __tablename__ = "leave_entitlements"
    __table_args__ = (
        CheckConstraint("total_days >= 0", name="ck_leave_entitlement_days_nonneg"),
        UniqueConstraint(
            "staff_id", "leave_type_id", "year", name="uq_leave_entitlement_staff_type_year"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leave_types.id", ondelete="CASCADE"), nullable=False, index=True
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    total_days: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    staff: Mapped[StaffProfile] = relationship("StaffProfile", foreign_keys=[staff_id])
    leave_type: Mapped[LeaveType] = relationship("LeaveType", foreign_keys=[leave_type_id])


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_leave_request_end_after_start"),
        Index("ix_leave_requests_staff_dates", "staff_id", "start_date", "end_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leave_types.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[RequestDecisionStatus] = mapped_column(
        Enum(RequestDecisionStatus, native_enum=False, length=32),
        nullable=False,
        default=RequestDecisionStatus.PENDING,
        index=True,
    )
    reviewed_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    supporting_doc_original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    supporting_doc_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    supporting_doc_content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    supporting_doc_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supporting_doc_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    staff: Mapped[StaffProfile] = relationship("StaffProfile", foreign_keys=[staff_id])
    leave_type: Mapped[LeaveType] = relationship("LeaveType", foreign_keys=[leave_type_id])
    reviewed_by: Mapped[StaffProfile | None] = relationship(
        "StaffProfile", foreign_keys=[reviewed_by_id]
    )


class Timesheet(Base):
    __tablename__ = "timesheets"
    __table_args__ = (
        CheckConstraint("actual_end_at > actual_start_at", name="ck_timesheet_end_after_start"),
        CheckConstraint("break_minutes >= 0", name="ck_timesheet_break_nonneg"),
        UniqueConstraint("shift_id", name="uq_timesheet_shift"),
        Index("ix_timesheets_staff_window", "staff_id", "actual_start_at", "actual_end_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shift_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("shifts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    staff_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actual_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TimesheetStatus] = mapped_column(
        Enum(TimesheetStatus, native_enum=False, length=32),
        nullable=False,
        default=TimesheetStatus.SUBMITTED,
        index=True,
    )
    revision_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reviewed_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    shift: Mapped[Shift] = relationship("Shift", foreign_keys=[shift_id])
    staff: Mapped[StaffProfile] = relationship("StaffProfile", foreign_keys=[staff_id])
    reviewed_by: Mapped[StaffProfile | None] = relationship(
        "StaffProfile", foreign_keys=[reviewed_by_id]
    )


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_recipient_unread", "recipient_id", "is_read", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recipient_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


class AgentProposalStatus(enum.StrEnum):
    PROPOSED = "PROPOSED"
    CONFIRMED = "CONFIRMED"
    DECLINED = "DECLINED"


class AgentActionProposal(Base):
    __tablename__ = "agent_action_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    actor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[AgentProposalStatus] = mapped_column(
        Enum(AgentProposalStatus, native_enum=False, length=32),
        nullable=False,
        default=AgentProposalStatus.PROPOSED,
        index=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


class DimStaffHistory(Base):
    __tablename__ = "dim_staff_history"
    __table_args__ = (
        Index(
            "uq_dim_staff_current",
            "staff_id",
            unique=True,
            sqlite_where=text("is_current = 1"),
            postgresql_where=text("is_current IS TRUE"),
        ),
    )

    history_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    staff_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    work_email: Mapped[str] = mapped_column(String(255), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    job_role: Mapped[str] = mapped_column(String(100), nullable=False)
    employment_status: Mapped[str] = mapped_column(String(32), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)


class DataImportDataset(enum.StrEnum):
    STAFF_PROFILES = "STAFF_PROFILES"
    SHIFTS = "SHIFTS"
    GOOGLE_FORM_SUBMISSIONS = "GOOGLE_FORM_SUBMISSIONS"


class DataImportStatus(enum.StrEnum):
    PREVIEWED = "PREVIEWED"
    APPLIED = "APPLIED"
    FAILED = "FAILED"


class DataImportJob(Base):
    __tablename__ = "data_import_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    import_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    dataset_type: Mapped[DataImportDataset] = mapped_column(
        Enum(DataImportDataset, native_enum=False, length=32), nullable=False, index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[DataImportStatus] = mapped_column(
        Enum(DataImportStatus, native_enum=False, length=32),
        nullable=False,
        default=DataImportStatus.PREVIEWED,
        index=True,
    )
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inserted_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_duplicates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_report_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EtlRunStatus(enum.StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class EtlRun(Base):
    __tablename__ = "etl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL")
    status: Mapped[EtlRunStatus] = mapped_column(
        Enum(EtlRunStatus, native_enum=False, length=32),
        nullable=False,
        default=EtlRunStatus.RUNNING,
        index=True,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_records_extracted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_loaded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_departments_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AnalyticsDepartmentDaily(Base):
    __tablename__ = "analytics_department_daily"
    __table_args__ = (
        UniqueConstraint("snapshot_date", "department", name="uq_analytics_dept_daily"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    active_staff_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scheduled_shifts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    covered_shifts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scheduled_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    recorded_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    overtime_indicator_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    approved_leave_requests_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pending_approvals_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified_credentials_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ready_staff_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_approval_turnaround_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    etl_run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("etl_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LoginRateLimit(Base):
    __tablename__ = "auth_rate_limits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rate_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
