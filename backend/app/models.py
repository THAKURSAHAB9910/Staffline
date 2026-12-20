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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    version: Mapped[PolicyVersion] = relationship("PolicyVersion", back_populates="chunks")
