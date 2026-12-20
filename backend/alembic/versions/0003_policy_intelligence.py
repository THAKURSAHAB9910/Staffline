"""Add policy intelligence tables and pgvector extension.

Revision ID: 0003_policy_intelligence
Revises: 0002_revoked_tokens
Create Date: 2026-12-20 16:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision: str = "0003_policy_intelligence"
down_revision: Union[str, None] = "0002_revoked_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "policy_documents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("visibility_scope", sa.String(length=32), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_attribution", sa.String(length=500), nullable=True),
        sa.Column("license_info", sa.String(length=255), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_policy_documents_code", "policy_documents", ["code"], unique=True)
    op.create_index("ix_policy_documents_category", "policy_documents", ["category"], unique=False)
    op.create_index(
        "ix_policy_documents_visibility_scope",
        "policy_documents",
        ["visibility_scope"],
        unique=False,
    )
    op.create_index("ix_policy_documents_department", "policy_documents", ["department"], unique=False)

    op.create_table(
        "policy_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("source_document_original_name", sa.String(length=255), nullable=True),
        sa.Column("source_document_storage_key", sa.String(length=255), nullable=True),
        sa.Column("source_document_content_type", sa.String(length=128), nullable=True),
        sa.Column("source_document_size_bytes", sa.Integer(), nullable=True),
        sa.Column("source_document_sha256", sa.String(length=64), nullable=True),
        sa.Column("uploaded_by_id", sa.Integer(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("version_number > 0", name="ck_policy_version_number_positive"),
        sa.ForeignKeyConstraint(["document_id"], ["policy_documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "version_number", name="uq_policy_document_version"),
    )
    op.create_index("ix_policy_versions_document_id", "policy_versions", ["document_id"], unique=False)
    op.create_index("ix_policy_versions_status", "policy_versions", ["status"], unique=False)
    op.create_index(
        "ix_policy_versions_processing_status",
        "policy_versions",
        ["processing_status"],
        unique=False,
    )
    op.create_index(
        "uq_active_policy_version",
        "policy_versions",
        ["document_id"],
        unique=True,
        sqlite_where=sa.text("status = 'ACTIVE'"),
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )

    embedding_col_type = Vector(64) if is_pg else sa.Text()
    op.create_table(
        "policy_chunks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("section_title", sa.String(length=200), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("has_injection_signal", sa.Boolean(), nullable=False),
        sa.Column("embedding", embedding_col_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["version_id"], ["policy_versions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_id", "chunk_index", name="uq_policy_version_chunk_idx"),
    )
    op.create_index("ix_policy_chunks_version_id", "policy_chunks", ["version_id"], unique=False)
    if is_pg:
        op.execute(
            "CREATE INDEX ix_policy_chunks_embedding_hnsw "
            "ON policy_chunks USING hnsw (embedding vector_cosine_ops)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_policy_chunks_embedding_hnsw")
    op.drop_index("ix_policy_chunks_version_id", table_name="policy_chunks")
    op.drop_table("policy_chunks")

    op.drop_index("uq_active_policy_version", table_name="policy_versions")
    op.drop_index("ix_policy_versions_processing_status", table_name="policy_versions")
    op.drop_index("ix_policy_versions_status", table_name="policy_versions")
    op.drop_index("ix_policy_versions_document_id", table_name="policy_versions")
    op.drop_table("policy_versions")

    op.drop_index("ix_policy_documents_department", table_name="policy_documents")
    op.drop_index("ix_policy_documents_visibility_scope", table_name="policy_documents")
    op.drop_index("ix_policy_documents_category", table_name="policy_documents")
    op.drop_index("ix_policy_documents_code", table_name="policy_documents")
    op.drop_table("policy_documents")
