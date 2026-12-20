"""Add auth_rate_limits table for shared distributed login rate limiting.

Revision ID: 0008_login_rate_limits
Revises: 0007_data_eng_scd2_analytics
Create Date: 2026-12-20 21:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_login_rate_limits"
down_revision: Union[str, None] = "0007_data_eng_scd2_analytics"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "auth_rate_limits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rate_key", sa.String(length=64), nullable=False),
        sa.Column("failure_count", sa.Integer(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rate_key"),
    )
    op.create_index("ix_auth_rate_limits_rate_key", "auth_rate_limits", ["rate_key"], unique=True)
    op.create_index("ix_auth_rate_limits_expires_at", "auth_rate_limits", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_auth_rate_limits_expires_at", table_name="auth_rate_limits")
    op.drop_index("ix_auth_rate_limits_rate_key", table_name="auth_rate_limits")
    op.drop_table("auth_rate_limits")
