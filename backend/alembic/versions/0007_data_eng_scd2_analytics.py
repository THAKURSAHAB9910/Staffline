"""Add SCD Type 2 dim_staff_history, data_import_jobs, etl_runs, and analytics_department_daily.

Revision ID: 0007_data_eng_scd2_analytics
Revises: 0006_agent_proposals
Create Date: 2026-12-20 19:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_data_eng_scd2_analytics"
down_revision: Union[str, None] = "0006_agent_proposals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dim_staff_history",
        sa.Column("history_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("staff_code", sa.String(length=32), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("work_email", sa.String(length=255), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("job_role", sa.String(length=100), nullable=False),
        sa.Column("employment_status", sa.String(length=32), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("record_hash", sa.String(length=64), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("history_id"),
    )
    op.create_index("ix_dim_staff_history_staff_id", "dim_staff_history", ["staff_id"], unique=False)
    op.create_index("ix_dim_staff_history_staff_code", "dim_staff_history", ["staff_code"], unique=False)
    op.create_index("ix_dim_staff_history_department", "dim_staff_history", ["department"], unique=False)
    op.create_index("ix_dim_staff_history_is_current", "dim_staff_history", ["is_current"], unique=False)
    op.create_index(
        "uq_dim_staff_current",
        "dim_staff_history",
        ["staff_id"],
        unique=True,
        sqlite_where=sa.text("is_current = 1"),
        postgresql_where=sa.text("is_current IS TRUE"),
    )

    op.create_table(
        "data_import_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("import_uid", sa.String(length=64), nullable=False),
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("source_checksum", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("valid_rows", sa.Integer(), nullable=False),
        sa.Column("invalid_rows", sa.Integer(), nullable=False),
        sa.Column("inserted_rows", sa.Integer(), nullable=False),
        sa.Column("skipped_duplicates", sa.Integer(), nullable=False),
        sa.Column("error_report_json", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by_id"], ["staff_profiles.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("import_uid"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_data_import_jobs_import_uid", "data_import_jobs", ["import_uid"], unique=True)
    op.create_index("ix_data_import_jobs_dataset_type", "data_import_jobs", ["dataset_type"], unique=False)
    op.create_index("ix_data_import_jobs_source_checksum", "data_import_jobs", ["source_checksum"], unique=False)
    op.create_index("ix_data_import_jobs_status", "data_import_jobs", ["status"], unique=False)
    op.create_index("ix_data_import_jobs_created_by_id", "data_import_jobs", ["created_by_id"], unique=False)
    op.create_index("ix_data_import_jobs_created_at", "data_import_jobs", ["created_at"], unique=False)

    op.create_table(
        "etl_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_uid", sa.String(length=64), nullable=False),
        sa.Column("trigger_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("source_records_extracted", sa.Integer(), nullable=False),
        sa.Column("rows_loaded", sa.Integer(), nullable=False),
        sa.Column("failed_departments_count", sa.Integer(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("triggered_by_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["triggered_by_id"], ["staff_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_uid"),
    )
    op.create_index("ix_etl_runs_run_uid", "etl_runs", ["run_uid"], unique=True)
    op.create_index("ix_etl_runs_status", "etl_runs", ["status"], unique=False)
    op.create_index("ix_etl_runs_started_at", "etl_runs", ["started_at"], unique=False)

    op.create_table(
        "analytics_department_daily",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("active_staff_count", sa.Integer(), nullable=False),
        sa.Column("scheduled_shifts_count", sa.Integer(), nullable=False),
        sa.Column("covered_shifts_count", sa.Integer(), nullable=False),
        sa.Column("scheduled_hours", sa.Float(), nullable=False),
        sa.Column("recorded_hours", sa.Float(), nullable=False),
        sa.Column("overtime_indicator_hours", sa.Float(), nullable=False),
        sa.Column("approved_leave_requests_count", sa.Integer(), nullable=False),
        sa.Column("pending_approvals_count", sa.Integer(), nullable=False),
        sa.Column("verified_credentials_count", sa.Integer(), nullable=False),
        sa.Column("ready_staff_count", sa.Integer(), nullable=False),
        sa.Column("avg_approval_turnaround_hours", sa.Float(), nullable=True),
        sa.Column("etl_run_id", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["etl_run_id"], ["etl_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("snapshot_date", "department", name="uq_analytics_dept_daily"),
    )
    op.create_index("ix_analytics_department_daily_snapshot_date", "analytics_department_daily", ["snapshot_date"], unique=False)
    op.create_index("ix_analytics_department_daily_department", "analytics_department_daily", ["department"], unique=False)
    op.create_index("ix_analytics_department_daily_etl_run_id", "analytics_department_daily", ["etl_run_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_analytics_department_daily_etl_run_id", table_name="analytics_department_daily")
    op.drop_index("ix_analytics_department_daily_department", table_name="analytics_department_daily")
    op.drop_index("ix_analytics_department_daily_snapshot_date", table_name="analytics_department_daily")
    op.drop_table("analytics_department_daily")

    op.drop_index("ix_etl_runs_started_at", table_name="etl_runs")
    op.drop_index("ix_etl_runs_status", table_name="etl_runs")
    op.drop_index("ix_etl_runs_run_uid", table_name="etl_runs")
    op.drop_table("etl_runs")

    op.drop_index("ix_data_import_jobs_created_at", table_name="data_import_jobs")
    op.drop_index("ix_data_import_jobs_created_by_id", table_name="data_import_jobs")
    op.drop_index("ix_data_import_jobs_status", table_name="data_import_jobs")
    op.drop_index("ix_data_import_jobs_source_checksum", table_name="data_import_jobs")
    op.drop_index("ix_data_import_jobs_dataset_type", table_name="data_import_jobs")
    op.drop_index("ix_data_import_jobs_import_uid", table_name="data_import_jobs")
    op.drop_table("data_import_jobs")

    op.drop_index("uq_dim_staff_current", table_name="dim_staff_history")
    op.drop_index("ix_dim_staff_history_is_current", table_name="dim_staff_history")
    op.drop_index("ix_dim_staff_history_department", table_name="dim_staff_history")
    op.drop_index("ix_dim_staff_history_staff_code", table_name="dim_staff_history")
    op.drop_index("ix_dim_staff_history_staff_id", table_name="dim_staff_history")
    op.drop_table("dim_staff_history")
