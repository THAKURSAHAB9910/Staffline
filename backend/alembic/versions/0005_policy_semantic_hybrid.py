"""Add semantic embedding metadata, 384-dim pgvector column, and FTS index.

Revision ID: 0005_policy_semantic_hybrid
Revises: 0004_workforce_operations
Create Date: 2026-12-20 19:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision: str = "0005_policy_semantic_hybrid"
down_revision: Union[str, None] = "0004_workforce_operations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    with op.batch_alter_table("policy_versions") as batch_op:
        batch_op.add_column(sa.Column("embedding_provider", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("embedding_model", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("embedding_dimensions", sa.Integer(), nullable=True))

    # Backfill existing policy_versions that already produced 64-dim deterministic embeddings
    op.execute(
        "UPDATE policy_versions SET embedding_provider = 'deterministic_hash', "
        "embedding_model = 'hash-blake2b-64', embedding_dimensions = 64 "
        "WHERE chunk_count > 0 AND embedding_provider IS NULL"
    )

    semantic_col_type = Vector(384) if is_pg else sa.Text()
    with op.batch_alter_table("policy_chunks") as batch_op:
        batch_op.add_column(sa.Column("embedding_semantic", semantic_col_type, nullable=True))
        batch_op.add_column(sa.Column("embedding_data", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("embedding_provider", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("embedding_model", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("embedding_dimensions", sa.Integer(), nullable=True))

    op.execute(
        "UPDATE policy_chunks SET embedding_provider = 'deterministic_hash', "
        "embedding_model = 'hash-blake2b-64', embedding_dimensions = 64 "
        "WHERE embedding IS NOT NULL AND embedding_provider IS NULL"
    )

    if is_pg:
        op.execute(
            "CREATE INDEX ix_policy_chunks_embedding_semantic_hnsw "
            "ON policy_chunks USING hnsw (embedding_semantic vector_cosine_ops)"
        )
        op.execute(
            "CREATE INDEX ix_policy_chunks_content_fts "
            "ON policy_chunks USING gin (to_tsvector('english', content))"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_policy_chunks_content_fts")
        op.execute("DROP INDEX IF EXISTS ix_policy_chunks_embedding_semantic_hnsw")

    with op.batch_alter_table("policy_chunks") as batch_op:
        batch_op.drop_column("embedding_dimensions")
        batch_op.drop_column("embedding_model")
        batch_op.drop_column("embedding_provider")
        batch_op.drop_column("embedding_data")
        batch_op.drop_column("embedding_semantic")

    with op.batch_alter_table("policy_versions") as batch_op:
        batch_op.drop_column("embedding_dimensions")
        batch_op.drop_column("embedding_model")
        batch_op.drop_column("embedding_provider")
