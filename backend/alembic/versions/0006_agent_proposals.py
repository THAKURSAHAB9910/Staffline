"""Add agent_action_proposals table for controlled action confirmation.

Revision ID: 0006_agent_proposals
Revises: 0005_policy_semantic_hybrid
Create Date: 2026-12-20 19:22:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_agent_proposals"
down_revision: Union[str, None] = "0005_policy_semantic_hybrid"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_action_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("proposal_uid", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("proposal_uid"),
    )
    op.create_index("ix_agent_action_proposals_proposal_uid", "agent_action_proposals", ["proposal_uid"], unique=True)
    op.create_index("ix_agent_action_proposals_actor_id", "agent_action_proposals", ["actor_id"], unique=False)
    op.create_index("ix_agent_action_proposals_action_type", "agent_action_proposals", ["action_type"], unique=False)
    op.create_index("ix_agent_action_proposals_status", "agent_action_proposals", ["status"], unique=False)
    op.create_index("ix_agent_action_proposals_created_at", "agent_action_proposals", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_agent_action_proposals_created_at", table_name="agent_action_proposals")
    op.drop_index("ix_agent_action_proposals_status", table_name="agent_action_proposals")
    op.drop_index("ix_agent_action_proposals_action_type", table_name="agent_action_proposals")
    op.drop_index("ix_agent_action_proposals_actor_id", table_name="agent_action_proposals")
    op.drop_index("ix_agent_action_proposals_proposal_uid", table_name="agent_action_proposals")
    op.drop_table("agent_action_proposals")
