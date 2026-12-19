"""Initial Staffline schema: staff profiles, credential catalogue, staff credentials, audit logs.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-20 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "staff_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("staff_code", sa.String(length=32), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("work_email", sa.String(length=255), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("job_role", sa.String(length=100), nullable=False),
        sa.Column("employment_status", sa.String(length=32), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("staff_code"),
        sa.UniqueConstraint("work_email"),
    )
    op.create_index("ix_staff_profiles_staff_code", "staff_profiles", ["staff_code"], unique=True)
    op.create_index("ix_staff_profiles_work_email", "staff_profiles", ["work_email"], unique=True)
    op.create_index("ix_staff_profiles_department", "staff_profiles", ["department"], unique=False)

    op.create_table(
        "credential_types",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("requires_verification", sa.Boolean(), nullable=False),
        sa.Column("is_required_for_readiness", sa.Boolean(), nullable=False),
        sa.Column("validity_period_days", sa.Integer(), nullable=True),
        sa.Column("requires_expiry_date", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "validity_period_days IS NULL OR validity_period_days > 0",
            name="ck_credential_type_validity_positive",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_credential_types_code", "credential_types", ["code"], unique=True)
    op.create_index("ix_credential_types_category", "credential_types", ["category"], unique=False)

    op.create_table(
        "staff_credentials",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("credential_type_id", sa.Integer(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("submission_status", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("verified_by_id", sa.Integer(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("source_document_original_name", sa.String(length=255), nullable=True),
        sa.Column("source_document_storage_key", sa.String(length=255), nullable=True),
        sa.Column("source_document_content_type", sa.String(length=128), nullable=True),
        sa.Column("source_document_size_bytes", sa.Integer(), nullable=True),
        sa.Column("source_document_sha256", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "expiry_date IS NULL OR expiry_date >= issue_date",
            name="ck_staff_credential_expiry_after_issue",
        ),
        sa.CheckConstraint(
            "source_document_size_bytes IS NULL OR source_document_size_bytes >= 0",
            name="ck_staff_credential_doc_size_nonneg",
        ),
        sa.ForeignKeyConstraint(["credential_type_id"], ["credential_types.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["verified_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_staff_credentials_staff_id", "staff_credentials", ["staff_id"], unique=False)
    op.create_index(
        "ix_staff_credentials_credential_type_id",
        "staff_credentials",
        ["credential_type_id"],
        unique=False,
    )
    op.create_index(
        "ix_staff_credentials_verification_status",
        "staff_credentials",
        ["verification_status"],
        unique=False,
    )
    op.create_index(
        "uq_active_staff_credential",
        "staff_credentials",
        ["staff_id", "credential_type_id"],
        unique=True,
        sqlite_where=sa.text("verification_status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED')"),
        postgresql_where=sa.text("verification_status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED')"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_email", sa.String(length=255), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"], unique=False)
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_index("ix_audit_logs_entity_type", "audit_logs", ["entity_type"], unique=False)
    op.create_index("ix_audit_logs_entity_id", "audit_logs", ["entity_id"], unique=False)
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_entity_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_entity_type", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("uq_active_staff_credential", table_name="staff_credentials")
    op.drop_index("ix_staff_credentials_verification_status", table_name="staff_credentials")
    op.drop_index("ix_staff_credentials_credential_type_id", table_name="staff_credentials")
    op.drop_index("ix_staff_credentials_staff_id", table_name="staff_credentials")
    op.drop_table("staff_credentials")

    op.drop_index("ix_credential_types_category", table_name="credential_types")
    op.drop_index("ix_credential_types_code", table_name="credential_types")
    op.drop_table("credential_types")

    op.drop_index("ix_staff_profiles_department", table_name="staff_profiles")
    op.drop_index("ix_staff_profiles_work_email", table_name="staff_profiles")
    op.drop_index("ix_staff_profiles_staff_code", table_name="staff_profiles")
    op.drop_table("staff_profiles")
