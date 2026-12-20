"""Add workforce operations tables: shifts, shift changes, leave, timesheets, notifications.

Revision ID: 0004_workforce_operations
Revises: 0003_policy_intelligence
Create Date: 2026-12-20 18:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_workforce_operations"
down_revision: Union[str, None] = "0003_policy_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "shifts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("role_title", sa.String(length=100), nullable=False),
        sa.Column("shift_date", sa.Date(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("break_minutes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("end_at > start_at", name="ck_shift_end_after_start"),
        sa.CheckConstraint("break_minutes >= 0", name="ck_shift_break_nonneg"),
        sa.ForeignKeyConstraint(["created_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shifts_staff_id", "shifts", ["staff_id"], unique=False)
    op.create_index("ix_shifts_department", "shifts", ["department"], unique=False)
    op.create_index("ix_shifts_shift_date", "shifts", ["shift_date"], unique=False)
    op.create_index("ix_shifts_start_at", "shifts", ["start_at"], unique=False)
    op.create_index("ix_shifts_end_at", "shifts", ["end_at"], unique=False)
    op.create_index("ix_shifts_status", "shifts", ["status"], unique=False)
    op.create_index("ix_shifts_staff_window", "shifts", ["staff_id", "start_at", "end_at"], unique=False)
    op.create_index("ix_shifts_dept_date", "shifts", ["department", "shift_date"], unique=False)

    op.create_table(
        "shift_change_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("shift_id", sa.Integer(), nullable=False),
        sa.Column("requester_id", sa.Integer(), nullable=False),
        sa.Column("proposed_replacement_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reviewed_by_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["proposed_replacement_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requester_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shift_change_requests_shift_id", "shift_change_requests", ["shift_id"], unique=False)
    op.create_index("ix_shift_change_requests_requester_id", "shift_change_requests", ["requester_id"], unique=False)
    op.create_index(
        "ix_shift_change_requests_proposed_replacement_id",
        "shift_change_requests",
        ["proposed_replacement_id"],
        unique=False,
    )
    op.create_index("ix_shift_change_requests_status", "shift_change_requests", ["status"], unique=False)
    op.create_index(
        "uq_pending_shift_change",
        "shift_change_requests",
        ["shift_id"],
        unique=True,
        sqlite_where=sa.text("status = 'PENDING'"),
        postgresql_where=sa.text("status = 'PENDING'"),
    )

    op.create_table(
        "leave_types",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("requires_document", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_leave_types_code", "leave_types", ["code"], unique=True)

    op.create_table(
        "leave_entitlements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("leave_type_id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("total_days", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("total_days >= 0", name="ck_leave_entitlement_days_nonneg"),
        sa.ForeignKeyConstraint(["leave_type_id"], ["leave_types.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("staff_id", "leave_type_id", "year", name="uq_leave_entitlement_staff_type_year"),
    )
    op.create_index("ix_leave_entitlements_staff_id", "leave_entitlements", ["staff_id"], unique=False)
    op.create_index("ix_leave_entitlements_leave_type_id", "leave_entitlements", ["leave_type_id"], unique=False)
    op.create_index("ix_leave_entitlements_year", "leave_entitlements", ["year"], unique=False)

    op.create_table(
        "leave_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("leave_type_id", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reviewed_by_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("supporting_doc_original_name", sa.String(length=255), nullable=True),
        sa.Column("supporting_doc_storage_key", sa.String(length=255), nullable=True),
        sa.Column("supporting_doc_content_type", sa.String(length=128), nullable=True),
        sa.Column("supporting_doc_size_bytes", sa.Integer(), nullable=True),
        sa.Column("supporting_doc_sha256", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name="ck_leave_request_end_after_start"),
        sa.ForeignKeyConstraint(["leave_type_id"], ["leave_types.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_leave_requests_staff_id", "leave_requests", ["staff_id"], unique=False)
    op.create_index("ix_leave_requests_leave_type_id", "leave_requests", ["leave_type_id"], unique=False)
    op.create_index("ix_leave_requests_start_date", "leave_requests", ["start_date"], unique=False)
    op.create_index("ix_leave_requests_end_date", "leave_requests", ["end_date"], unique=False)
    op.create_index("ix_leave_requests_status", "leave_requests", ["status"], unique=False)
    op.create_index("ix_leave_requests_staff_dates", "leave_requests", ["staff_id", "start_date", "end_date"], unique=False)

    op.create_table(
        "timesheets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("shift_id", sa.Integer(), nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("actual_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actual_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("break_minutes", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("revision_count", sa.Integer(), nullable=False),
        sa.Column("reviewed_by_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("actual_end_at > actual_start_at", name="ck_timesheet_end_after_start"),
        sa.CheckConstraint("break_minutes >= 0", name="ck_timesheet_break_nonneg"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shift_id", name="uq_timesheet_shift"),
    )
    op.create_index("ix_timesheets_shift_id", "timesheets", ["shift_id"], unique=False)
    op.create_index("ix_timesheets_staff_id", "timesheets", ["staff_id"], unique=False)
    op.create_index("ix_timesheets_status", "timesheets", ["status"], unique=False)
    op.create_index("ix_timesheets_staff_window", "timesheets", ["staff_id", "actual_start_at", "actual_end_at"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("recipient_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["recipient_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key"),
    )
    op.create_index("ix_notifications_recipient_id", "notifications", ["recipient_id"], unique=False)
    op.create_index("ix_notifications_event_type", "notifications", ["event_type"], unique=False)
    op.create_index("ix_notifications_is_read", "notifications", ["is_read"], unique=False)
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"], unique=False)
    op.create_index(
        "ix_notifications_recipient_unread",
        "notifications",
        ["recipient_id", "is_read", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_recipient_unread", table_name="notifications")
    op.drop_index("ix_notifications_created_at", table_name="notifications")
    op.drop_index("ix_notifications_is_read", table_name="notifications")
    op.drop_index("ix_notifications_event_type", table_name="notifications")
    op.drop_index("ix_notifications_recipient_id", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_timesheets_staff_window", table_name="timesheets")
    op.drop_index("ix_timesheets_status", table_name="timesheets")
    op.drop_index("ix_timesheets_staff_id", table_name="timesheets")
    op.drop_index("ix_timesheets_shift_id", table_name="timesheets")
    op.drop_table("timesheets")

    op.drop_index("ix_leave_requests_staff_dates", table_name="leave_requests")
    op.drop_index("ix_leave_requests_status", table_name="leave_requests")
    op.drop_index("ix_leave_requests_end_date", table_name="leave_requests")
    op.drop_index("ix_leave_requests_start_date", table_name="leave_requests")
    op.drop_index("ix_leave_requests_leave_type_id", table_name="leave_requests")
    op.drop_index("ix_leave_requests_staff_id", table_name="leave_requests")
    op.drop_table("leave_requests")

    op.drop_index("ix_leave_entitlements_year", table_name="leave_entitlements")
    op.drop_index("ix_leave_entitlements_leave_type_id", table_name="leave_entitlements")
    op.drop_index("ix_leave_entitlements_staff_id", table_name="leave_entitlements")
    op.drop_table("leave_entitlements")

    op.drop_index("ix_leave_types_code", table_name="leave_types")
    op.drop_table("leave_types")

    op.drop_index("uq_pending_shift_change", table_name="shift_change_requests")
    op.drop_index("ix_shift_change_requests_status", table_name="shift_change_requests")
    op.drop_index("ix_shift_change_requests_proposed_replacement_id", table_name="shift_change_requests")
    op.drop_index("ix_shift_change_requests_requester_id", table_name="shift_change_requests")
    op.drop_index("ix_shift_change_requests_shift_id", table_name="shift_change_requests")
    op.drop_table("shift_change_requests")

    op.drop_index("ix_shifts_dept_date", table_name="shifts")
    op.drop_index("ix_shifts_staff_window", table_name="shifts")
    op.drop_index("ix_shifts_status", table_name="shifts")
    op.drop_index("ix_shifts_end_at", table_name="shifts")
    op.drop_index("ix_shifts_start_at", table_name="shifts")
    op.drop_index("ix_shifts_shift_date", table_name="shifts")
    op.drop_index("ix_shifts_department", table_name="shifts")
    op.drop_index("ix_shifts_staff_id", table_name="shifts")
    op.drop_table("shifts")
