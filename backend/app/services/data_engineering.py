import csv
import hashlib
import io
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AnalyticsDepartmentDaily,
    CredentialStatus,
    DataImportDataset,
    DataImportJob,
    DataImportStatus,
    DimStaffHistory,
    EmploymentStatus,
    EtlRun,
    EtlRunStatus,
    LeaveRequest,
    RequestDecisionStatus,
    Shift,
    ShiftChangeRequest,
    ShiftStatus,
    StaffCredential,
    StaffProfile,
    StaffRole,
    Timesheet,
    TimesheetStatus,
)
from app.security import hash_password
from app.services.audit import record_audit_event
from app.services.readiness import compute_staff_readiness
from app.services.scd2 import backfill_all_staff_scd2, sync_staff_scd2

MAX_IMPORT_ROWS = 2000


class StaffImportRowContract(BaseModel):
    staff_code: str = Field(min_length=3, max_length=32)
    full_name: str = Field(min_length=2, max_length=150)
    work_email: str = Field(min_length=5, max_length=255)
    department: str = Field(min_length=2, max_length=100)
    job_role: str = Field(min_length=2, max_length=100)
    employment_status: EmploymentStatus = EmploymentStatus.ACTIVE
    role: StaffRole = StaffRole.STAFF

    @field_validator("staff_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("work_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("work_email must be a valid email address.")
        return cleaned


class ShiftImportRowContract(BaseModel):
    staff_code: str = Field(min_length=3, max_length=32)
    department: str = Field(min_length=2, max_length=100)
    role_title: str = Field(min_length=2, max_length=100)
    start_at: datetime
    end_at: datetime
    break_minutes: int = Field(default=30, ge=0, le=360)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("staff_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_window(self) -> "ShiftImportRowContract":
        start = (
            self.start_at.replace(tzinfo=UTC)
            if self.start_at.tzinfo is None
            else self.start_at.astimezone(UTC)
        )
        end = (
            self.end_at.replace(tzinfo=UTC)
            if self.end_at.tzinfo is None
            else self.end_at.astimezone(UTC)
        )
        if end <= start:
            raise ValueError("end_at must be strictly after start_at.")
        if (end - start).total_seconds() > 24 * 3600:
            raise ValueError("Shift duration cannot exceed 24 hours.")
        return self


DATA_CONTRACTS: list[dict[str, Any]] = [
    {
        "dataset_type": DataImportDataset.STAFF_PROFILES.value,
        "version": "1.0",
        "required_fields": ["staff_code", "full_name", "work_email", "department", "job_role"],
        "optional_fields": ["employment_status", "role"],
        "uniqueness": ["staff_code", "work_email"],
        "valid_statuses": [s.value for s in EmploymentStatus],
        "compatibility_rule": "Additive optional fields only; required fields and uniqueness keys cannot be dropped without a new contract version.",
    },
    {
        "dataset_type": DataImportDataset.SHIFTS.value,
        "version": "1.0",
        "required_fields": ["staff_code", "department", "role_title", "start_at", "end_at"],
        "optional_fields": ["break_minutes", "notes"],
        "uniqueness": ["(staff_code, start_at, end_at) with non-overlapping active shifts"],
        "valid_statuses": [s.value for s in ShiftStatus],
        "compatibility_rule": "ISO-8601 timestamps required; referential integrity requires active staff_code in staff_profiles.",
    },
]


def _parse_csv_rows(raw_bytes: bytes) -> list[dict[str, str]]:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must be valid UTF-8 text.",
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is empty or missing header columns.",
        )
    rows = list(reader)
    if len(rows) > MAX_IMPORT_ROWS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"CSV exceeds maximum {MAX_IMPORT_ROWS} rows per import.",
        )
    return rows


def _validate_import_rows(
    db: Session,
    *,
    dataset_type: DataImportDataset,
    raw_rows: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    valid_records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    duplicate_count = 0

    if dataset_type == DataImportDataset.STAFF_PROFILES:
        existing_codes = set(db.scalars(select(StaffProfile.staff_code)).all())
        existing_emails = {e.lower() for e in db.scalars(select(StaffProfile.work_email)).all()}
        seen_codes: set[str] = set()
        seen_emails: set[str] = set()

        for idx, row in enumerate(raw_rows, start=2):
            cleaned = {k.strip(): (v.strip() if v is not None else "") for k, v in row.items() if k}
            if not cleaned.get("employment_status"):
                cleaned["employment_status"] = EmploymentStatus.ACTIVE.value
            if not cleaned.get("role"):
                cleaned["role"] = StaffRole.STAFF.value
            try:
                contract = StaffImportRowContract.model_validate(cleaned)
            except ValidationError as exc:
                errors.append({"row": idx, "error": exc.errors()[0].get("msg", "Validation error")})
                continue

            if (
                contract.staff_code in existing_codes
                or contract.work_email in existing_emails
                or contract.staff_code in seen_codes
                or contract.work_email in seen_emails
            ):
                duplicate_count += 1
                errors.append(
                    {
                        "row": idx,
                        "error": f"Duplicate staff_code ({contract.staff_code}) or work_email ({contract.work_email}).",
                    }
                )
                continue

            seen_codes.add(contract.staff_code)
            seen_emails.add(contract.work_email)
            valid_records.append(contract.model_dump())
        return valid_records, errors, duplicate_count

    # SHIFTS dataset
    staff_by_code = {s.staff_code.upper(): s for s in db.scalars(select(StaffProfile)).all()}
    seen_shift_windows: list[tuple[int, datetime, datetime]] = []

    for idx, row in enumerate(raw_rows, start=2):
        cleaned = {k.strip(): (v.strip() if v is not None else "") for k, v in row.items() if k}
        if cleaned.get("break_minutes") == "":
            cleaned["break_minutes"] = "30"
        if cleaned.get("notes") == "":
            cleaned["notes"] = None
        try:
            contract = ShiftImportRowContract.model_validate(cleaned)
        except ValidationError as exc:
            errors.append({"row": idx, "error": exc.errors()[0].get("msg", "Validation error")})
            continue

        staff = staff_by_code.get(contract.staff_code)
        if staff is None:
            errors.append(
                {
                    "row": idx,
                    "error": f"Unknown staff_code '{contract.staff_code}' (referential integrity failure).",
                }
            )
            continue
        if staff.employment_status != EmploymentStatus.ACTIVE:
            errors.append(
                {
                    "row": idx,
                    "error": f"Staff '{contract.staff_code}' is {staff.employment_status.value}, not ACTIVE.",
                }
            )
            continue
        if staff.department != contract.department:
            errors.append(
                {
                    "row": idx,
                    "error": f"Department mismatch for {contract.staff_code}: expected '{staff.department}', got '{contract.department}'.",
                }
            )
            continue

        start_utc = (
            contract.start_at.replace(tzinfo=UTC)
            if contract.start_at.tzinfo is None
            else contract.start_at.astimezone(UTC)
        )
        end_utc = (
            contract.end_at.replace(tzinfo=UTC)
            if contract.end_at.tzinfo is None
            else contract.end_at.astimezone(UTC)
        )

        # Check overlap against existing DB shifts
        db_overlap = db.scalar(
            select(Shift).where(
                Shift.staff_id == staff.id,
                Shift.status != ShiftStatus.CANCELLED,
                Shift.start_at < end_utc,
                Shift.end_at > start_utc,
            )
        )
        in_file_overlap = any(
            sid == staff.id and s_start < end_utc and s_end > start_utc
            for sid, s_start, s_end in seen_shift_windows
        )
        if db_overlap is not None or in_file_overlap:
            duplicate_count += 1
            errors.append(
                {
                    "row": idx,
                    "error": f"Overlapping or duplicate shift for {contract.staff_code} at {start_utc.isoformat()}.",
                }
            )
            continue

        seen_shift_windows.append((staff.id, start_utc, end_utc))
        valid_records.append(
            {
                "staff_id": staff.id,
                "department": contract.department,
                "role_title": contract.role_title,
                "shift_date": start_utc.date(),
                "start_at": start_utc,
                "end_at": end_utc,
                "break_minutes": contract.break_minutes,
                "notes": contract.notes,
            }
        )

    return valid_records, errors, duplicate_count


def preview_csv_import(
    db: Session,
    *,
    actor: StaffProfile,
    dataset_type: DataImportDataset,
    filename: str,
    raw_bytes: bytes,
    idempotency_key: str | None = None,
) -> tuple[DataImportJob, list[dict[str, Any]]]:
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    raw_rows = _parse_csv_rows(raw_bytes)
    valid_records, errors, duplicate_count = _validate_import_rows(
        db, dataset_type=dataset_type, raw_rows=raw_rows
    )

    if idempotency_key:
        existing = db.scalar(
            select(DataImportJob).where(DataImportJob.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing, json.loads(existing.error_report_json or "[]")

    job = DataImportJob(
        import_uid=uuid4().hex,
        dataset_type=dataset_type,
        idempotency_key=idempotency_key,
        source_checksum=checksum,
        filename=filename[:255],
        status=DataImportStatus.PREVIEWED,
        total_rows=len(raw_rows),
        valid_rows=len(valid_records),
        invalid_rows=len(errors),
        inserted_rows=0,
        skipped_duplicates=duplicate_count,
        error_report_json=json.dumps(errors[:100]),
        created_by_id=actor.id,
    )
    db.add(job)
    record_audit_event(
        db,
        actor=actor,
        action="DATA_IMPORT_PREVIEWED",
        entity_type="data_import_job",
        entity_id=job.import_uid,
        summary=f"Previewed {dataset_type.value} CSV import ({len(valid_records)} valid, {len(errors)} invalid).",
    )
    db.commit()
    db.refresh(job)
    return job, errors


def apply_csv_import(
    db: Session,
    *,
    actor: StaffProfile,
    dataset_type: DataImportDataset,
    filename: str,
    raw_bytes: bytes,
    idempotency_key: str | None = None,
    allow_partial: bool = False,
) -> tuple[DataImportJob, list[dict[str, Any]]]:
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    if idempotency_key:
        existing = db.scalar(
            select(DataImportJob).where(DataImportJob.idempotency_key == idempotency_key)
        )
        if existing is not None and existing.status == DataImportStatus.APPLIED:
            return existing, json.loads(existing.error_report_json or "[]")

    raw_rows = _parse_csv_rows(raw_bytes)
    valid_records, errors, duplicate_count = _validate_import_rows(
        db, dataset_type=dataset_type, raw_rows=raw_rows
    )

    if errors and not allow_partial:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Import validation failed; no rows were applied.",
                "invalid_rows": len(errors),
                "errors": errors[:50],
            },
        )

    now = datetime.now(UTC)
    inserted = 0
    try:
        if dataset_type == DataImportDataset.STAFF_PROFILES:
            default_pw_hash = hash_password("StafflineImport2026!")
            for rec in valid_records:
                staff = StaffProfile(
                    staff_code=rec["staff_code"],
                    full_name=rec["full_name"],
                    work_email=rec["work_email"],
                    department=rec["department"],
                    job_role=rec["job_role"],
                    employment_status=rec["employment_status"],
                    role=rec["role"],
                    password_hash=default_pw_hash,
                )
                db.add(staff)
                db.flush()
                sync_staff_scd2(db, staff, effective_at=now)
                inserted += 1
        else:
            for rec in valid_records:
                shift = Shift(
                    staff_id=rec["staff_id"],
                    department=rec["department"],
                    role_title=rec["role_title"],
                    shift_date=rec["shift_date"],
                    start_at=rec["start_at"],
                    end_at=rec["end_at"],
                    break_minutes=rec["break_minutes"],
                    status=ShiftStatus.SCHEDULED,
                    notes=rec["notes"],
                    created_by_id=actor.id,
                )
                db.add(shift)
                inserted += 1

        job = DataImportJob(
            import_uid=uuid4().hex,
            dataset_type=dataset_type,
            idempotency_key=idempotency_key,
            source_checksum=checksum,
            filename=filename[:255],
            status=DataImportStatus.APPLIED,
            total_rows=len(raw_rows),
            valid_rows=len(valid_records),
            invalid_rows=len(errors),
            inserted_rows=inserted,
            skipped_duplicates=duplicate_count,
            error_report_json=json.dumps(errors[:100]),
            created_by_id=actor.id,
            applied_at=now,
        )
        db.add(job)
        record_audit_event(
            db,
            actor=actor,
            action="DATA_IMPORT_APPLIED",
            entity_type="data_import_job",
            entity_id=job.import_uid,
            summary=f"Applied {dataset_type.value} CSV import: {inserted} inserted, {len(errors)} invalid.",
            details={
                "dataset_type": dataset_type.value,
                "checksum": checksum,
                "inserted_rows": inserted,
                "invalid_rows": len(errors),
            },
        )
        db.commit()
        db.refresh(job)
        return job, errors
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Import failed and rolled back cleanly ({type(exc).__name__}).",
        ) from exc


def run_workforce_etl(
    db: Session,
    *,
    actor: StaffProfile | None,
    start_date: date,
    end_date: date,
    trigger_type: str = "MANUAL",
    simulate_failure_department: str | None = None,
) -> EtlRun:
    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="end_date must be on or after start_date.",
        )
    if (end_date - start_date).days > 90:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="ETL date window cannot exceed 90 days per run.",
        )

    backfill_all_staff_scd2(db)

    run = EtlRun(
        run_uid=uuid4().hex,
        trigger_type=trigger_type,
        status=EtlRunStatus.RUNNING,
        start_date=start_date,
        end_date=end_date,
        source_records_extracted=0,
        rows_loaded=0,
        failed_departments_count=0,
        triggered_by_id=actor.id if actor else None,
    )
    db.add(run)
    db.flush()

    departments = sorted(
        {
            d
            for d in db.scalars(
                select(DimStaffHistory.department).where(DimStaffHistory.is_current.is_(True))
            ).all()
            if d
        }
    )

    all_staff = list(db.scalars(select(StaffProfile)).all())
    all_shifts = list(
        db.scalars(
            select(Shift).where(Shift.shift_date >= start_date, Shift.shift_date <= end_date)
        ).all()
    )
    all_timesheets = list(db.scalars(select(Timesheet)).all())
    all_leaves = list(
        db.scalars(
            select(LeaveRequest).where(
                LeaveRequest.start_date <= end_date, LeaveRequest.end_date >= start_date
            )
        ).all()
    )
    all_shift_changes = list(db.scalars(select(ShiftChangeRequest)).all())
    all_creds = list(db.scalars(select(StaffCredential)).all())

    run.source_records_extracted = (
        len(all_staff)
        + len(all_shifts)
        + len(all_timesheets)
        + len(all_leaves)
        + len(all_shift_changes)
        + len(all_creds)
    )

    ts_by_shift = {ts.shift_id: ts for ts in all_timesheets}
    readiness_cache = {
        s.id: compute_staff_readiness(db, s, as_of_date=end_date).overall_status for s in all_staff
    }

    rows_loaded = 0
    failed_depts: list[str] = []
    now = datetime.now(UTC)

    for dept in departments:
        try:
            with db.begin_nested():
                if simulate_failure_department and dept == simulate_failure_department:
                    raise RuntimeError(f"Simulated ETL failure for department {dept}")

                dept_staff = [s for s in all_staff if s.department == dept]
                dept_staff_ids = {s.id for s in dept_staff}
                active_staff_count = sum(
                    1 for s in dept_staff if s.employment_status == EmploymentStatus.ACTIVE
                )
                ready_staff_count = sum(
                    1
                    for s in dept_staff
                    if s.employment_status == EmploymentStatus.ACTIVE
                    and readiness_cache.get(s.id) == "READY"
                )
                verified_creds_count = sum(
                    1
                    for c in all_creds
                    if c.staff_id in dept_staff_ids
                    and c.verification_status == CredentialStatus.VERIFIED
                )

                cur_date = start_date
                while cur_date <= end_date:
                    day_shifts = [
                        sh
                        for sh in all_shifts
                        if sh.department == dept and sh.shift_date == cur_date
                    ]
                    scheduled_shifts_count = len(day_shifts)
                    covered_shifts_count = sum(
                        1
                        for sh in day_shifts
                        if sh.status in {ShiftStatus.SCHEDULED, ShiftStatus.COMPLETED}
                    )

                    sched_hours = 0.0
                    rec_hours = 0.0
                    overtime_hours = 0.0
                    for sh in day_shifts:
                        if sh.status != ShiftStatus.CANCELLED:
                            s_hrs = max(
                                0.0,
                                ((sh.end_at - sh.start_at).total_seconds() / 3600.0)
                                - (sh.break_minutes / 60.0),
                            )
                            sched_hours += s_hrs
                        ts = ts_by_shift.get(sh.id)
                        if ts is not None and ts.status in {
                            TimesheetStatus.SUBMITTED,
                            TimesheetStatus.APPROVED,
                        }:
                            r_hrs = max(
                                0.0,
                                ((ts.actual_end_at - ts.actual_start_at).total_seconds() / 3600.0)
                                - (ts.break_minutes / 60.0),
                            )
                            rec_hours += r_hrs
                            if sh.status != ShiftStatus.CANCELLED and r_hrs > s_hrs:
                                overtime_hours += r_hrs - s_hrs

                    approved_leaves_count = sum(
                        1
                        for lv in all_leaves
                        if lv.staff_id in dept_staff_ids
                        and lv.status == RequestDecisionStatus.APPROVED
                        and lv.start_date <= cur_date <= lv.end_date
                    )

                    pending_approvals_count = (
                        sum(
                            1
                            for lv in all_leaves
                            if lv.staff_id in dept_staff_ids
                            and lv.status == RequestDecisionStatus.PENDING
                        )
                        + sum(
                            1
                            for sc in all_shift_changes
                            if sc.requester_id in dept_staff_ids
                            and sc.status == RequestDecisionStatus.PENDING
                        )
                        + sum(
                            1
                            for ts in all_timesheets
                            if ts.staff_id in dept_staff_ids
                            and ts.status == TimesheetStatus.SUBMITTED
                        )
                    )

                    turnaround_samples: list[float] = []
                    for lv in all_leaves:
                        if lv.staff_id in dept_staff_ids and lv.reviewed_at and lv.created_at:
                            turnaround_samples.append(
                                max(0.0, (lv.reviewed_at - lv.created_at).total_seconds() / 3600.0)
                            )
                    for sc in all_shift_changes:
                        if sc.requester_id in dept_staff_ids and sc.reviewed_at and sc.created_at:
                            turnaround_samples.append(
                                max(0.0, (sc.reviewed_at - sc.created_at).total_seconds() / 3600.0)
                            )
                    avg_turnaround = (
                        round(sum(turnaround_samples) / len(turnaround_samples), 2)
                        if turnaround_samples
                        else None
                    )

                    existing_snap = db.scalar(
                        select(AnalyticsDepartmentDaily).where(
                            AnalyticsDepartmentDaily.snapshot_date == cur_date,
                            AnalyticsDepartmentDaily.department == dept,
                        )
                    )
                    if existing_snap is None:
                        existing_snap = AnalyticsDepartmentDaily(
                            snapshot_date=cur_date,
                            department=dept,
                            etl_run_id=run.id,
                        )
                        db.add(existing_snap)

                    existing_snap.active_staff_count = active_staff_count
                    existing_snap.scheduled_shifts_count = scheduled_shifts_count
                    existing_snap.covered_shifts_count = covered_shifts_count
                    existing_snap.scheduled_hours = round(sched_hours, 2)
                    existing_snap.recorded_hours = round(rec_hours, 2)
                    existing_snap.overtime_indicator_hours = round(overtime_hours, 2)
                    existing_snap.approved_leave_requests_count = approved_leaves_count
                    existing_snap.pending_approvals_count = pending_approvals_count
                    existing_snap.verified_credentials_count = verified_creds_count
                    existing_snap.ready_staff_count = ready_staff_count
                    existing_snap.avg_approval_turnaround_hours = avg_turnaround
                    existing_snap.etl_run_id = run.id
                    existing_snap.computed_at = now
                    rows_loaded += 1
                    cur_date += timedelta(days=1)
        except Exception as exc:
            failed_depts.append(f"{dept}: {exc}")

    run.rows_loaded = rows_loaded
    run.failed_departments_count = len(failed_depts)
    run.finished_at = datetime.now(UTC)
    if failed_depts and rows_loaded > 0:
        run.status = EtlRunStatus.PARTIAL
        run.error_summary = "; ".join(failed_depts)[:1000]
    elif failed_depts and rows_loaded == 0:
        run.status = EtlRunStatus.FAILED
        run.error_summary = "; ".join(failed_depts)[:1000]
    else:
        run.status = EtlRunStatus.COMPLETED

    if actor is not None:
        record_audit_event(
            db,
            actor=actor,
            action="ETL_RUN_EXECUTED",
            entity_type="etl_run",
            entity_id=run.run_uid,
            summary=f"Workforce ETL {run.status.value}: loaded {rows_loaded} daily snapshots.",
            details={
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "rows_loaded": rows_loaded,
                "failed_departments_count": len(failed_depts),
            },
        )
    db.commit()
    db.refresh(run)
    return run
