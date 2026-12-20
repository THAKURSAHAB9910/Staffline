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
    CredentialType,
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
from app.services.scd2 import backfill_all_staff_scd2, compute_staff_attribute_hash, sync_staff_scd2

# Tested safe synchronous bound (5,000 rows: ~0.51s preview / ~13.74s apply / ~10 MB peak RAM)
MAX_IMPORT_ROWS = 5_000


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
    {
        "dataset_type": DataImportDataset.GOOGLE_FORM_SUBMISSIONS.value,
        "version": "1.0",
        "required_fields": [
            "Email Address / work_email",
            "Full Name / full_name",
            "Department",
            "Job Role / Role",
        ],
        "optional_fields": ["Timestamp", "Staff Code", "Credential / Task", "Notes"],
        "uniqueness": [
            "work_email / staff_code matched against staff_profiles; auto-categorized into new vs existing"
        ],
        "valid_statuses": [
            "NEW_APPLICANT_ONBOARDING",
            "EXISTING_STAFF_CREDENTIAL_ASSIGNMENT",
            "EXISTING_STAFF_PROFILE_UPDATE",
            "NO_ACTION_ALREADY_UP_TO_DATE",
        ],
        "compatibility_rule": "Supports Google Forms CSV header aliases; automatically assigns non-existing required credentials and allows manual overrides before apply.",
    },
]


def _decode_tabular_text(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Tabular file could not be decoded as text.",
    )


def _detect_csv_delimiter(sample_text: str) -> str:
    first_lines = "\n".join(sample_text.splitlines()[:5])
    if first_lines.strip():
        try:
            dialect = csv.Sniffer().sniff(first_lines, delimiters=",;\t|")
            return dialect.delimiter
        except csv.Error:
            pass
    header = sample_text.splitlines()[0] if sample_text else ""
    best = ","
    best_cnt = header.count(",")
    for sep in ("\t", ";", "|"):
        cnt = header.count(sep)
        if cnt > best_cnt:
            best = sep
            best_cnt = cnt
    return best


def _parse_csv_rows(raw_bytes: bytes) -> list[dict[str, str]]:
    text = _decode_tabular_text(raw_bytes)
    delimiter = _detect_csv_delimiter(text)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is empty or missing header columns.",
        )
    rows: list[dict[str, str]] = []
    for count, row in enumerate(reader, start=1):
        if count > MAX_IMPORT_ROWS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CSV exceeds maximum {MAX_IMPORT_ROWS} rows per import.",
            )
        rows.append(row)
    return rows


def _parse_any_tabular_rows(raw_bytes: bytes, filename: str) -> list[dict[str, str]]:
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if ext == ".xlsx" or raw_bytes[:4] == b"PK\x03\x04":
        try:
            import openpyxl
        except ImportError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Excel (.xlsx) support library is unavailable.",
            ) from exc
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            ws = wb.active
            row_iter = ws.iter_rows(values_only=True)
            header_tuple = next(row_iter, None)
            if not header_tuple:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Excel workbook is empty or missing header row.",
                )
            headers = [
                str(h).strip() if h is not None and str(h).strip() else f"col_{i + 1}"
                for i, h in enumerate(header_tuple)
            ]
            rows: list[dict[str, str]] = []
            for count, vals in enumerate(row_iter, start=1):
                if count > MAX_IMPORT_ROWS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"File exceeds maximum {MAX_IMPORT_ROWS} rows per import.",
                    )
                if not any(v is not None and str(v).strip() for v in vals):
                    continue
                row_dict = {
                    headers[i]: (
                        str(vals[i]).strip() if i < len(vals) and vals[i] is not None else ""
                    )
                    for i in range(len(headers))
                }
                rows.append(row_dict)
            if not rows:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Excel workbook contains no non-empty data rows.",
                )
            return rows
        finally:
            wb.close()

    if ext in {".json", ".ndjson"} or raw_bytes.lstrip()[:1] in {b"[", b"{"}:
        text = _decode_tabular_text(raw_bytes).strip()
        records: list[dict[str, Any]] = []
        try:
            loaded = json.loads(text)
            if isinstance(loaded, list):
                records = [r for r in loaded if isinstance(r, dict)]
            elif isinstance(loaded, dict):
                for key in ("rows", "data", "records", "items"):
                    if isinstance(loaded.get(key), list):
                        records = [r for r in loaded[key] if isinstance(r, dict)]
                        break
                if not records:
                    records = [loaded]
        except ValueError:
            # Fallback to NDJSON (line-delimited JSON objects)
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        records.append(obj)
                except ValueError:
                    records = []
                    break
        if records:
            if len(records) > MAX_IMPORT_ROWS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"JSON dataset exceeds maximum {MAX_IMPORT_ROWS} rows per import.",
                )
            return [
                {str(k): ("" if v is None else str(v).strip()) for k, v in rec.items()}
                for rec in records
            ]

    return _parse_csv_rows(raw_bytes)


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


_GFORM_ALIASES: dict[str, tuple[str, ...]] = {
    "work_email": (
        "work_email",
        "email address",
        "email",
        "work email",
        "e-mail",
        "applicant email",
        "staff email",
    ),
    "full_name": (
        "full_name",
        "full name",
        "name",
        "applicant name",
        "staff name",
        "employee name",
    ),
    "staff_code": ("staff_code", "staff code", "employee id", "employee code", "id"),
    "department": ("department", "dept", "unit", "team", "ward", "division"),
    "job_role": ("job_role", "job role", "role", "position", "title", "job title"),
    "credential_code": (
        "credential_code",
        "credential",
        "credentials",
        "certification",
        "certifications",
        "task",
        "tasks",
        "requested credential",
        "license",
    ),
    "notes": ("notes", "comments", "reason", "details", "description"),
}


def _resolve_header_map(
    sample_keys: list[str],
    aliases_map: dict[str, tuple[str, ...]],
) -> dict[str, str | None]:
    lowered_to_orig = {k.strip().lower(): k for k in sample_keys if k}
    resolved: dict[str, str | None] = {}
    for field, aliases in aliases_map.items():
        matched_key = None
        for alias in aliases:
            if alias in lowered_to_orig:
                matched_key = lowered_to_orig[alias]
                break
        resolved[field] = matched_key
    return resolved


_PUBLIC_WORKFORCE_ALIASES: dict[str, tuple[str, ...]] = {
    "county": (
        "cnty_name",
        "county_name",
        "county",
        "common county name",
        "county name",
        "cnty_name_st_abbrev",
    ),
    "state": ("st_abbrev", "common state abbr", "state", "st_name", "state name", "state_abbr"),
    "fips": ("fips_st_cnty", "cnty_fips", "fips", "hpsa id", "hpsa source id", "provnum", "ccn"),
    "facility": (
        "hpsa name",
        "hpsa_name",
        "provname",
        "facility name",
        "organization",
        "site name",
    ),
    "discipline": (
        "discipline class description",
        "discipline",
        "speciality",
        "specialty",
        "provider type",
    ),
}


def _clean_slug(raw: str, max_len: int = 24) -> str:
    chars = [ch.lower() if ch.isalnum() else "-" for ch in raw.strip()]
    slug = "".join(chars).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug[:max_len].strip("-") or "row"


def _extract_public_workforce_fallback(
    raw: dict[str, str],
    pub_map: dict[str, str | None],
    idx: int,
) -> tuple[str, str, str, str, str, str] | None:
    def _get(field: str) -> str:
        orig_key = pub_map.get(field)
        if not orig_key:
            return ""
        val = raw.get(orig_key)
        return val.strip() if val is not None else ""

    county = _get("county")
    state = _get("state")
    fips = _get("fips")
    facility = _get("facility")
    discipline = _get("discipline")

    if not any([county, fips, facility]):
        return None

    loc_label = ", ".join(p for p in [county, state] if p) or facility or f"Unit {idx}"
    full_name = f"{facility or loc_label} Workforce Lead"[:150]
    code_seed = _clean_slug(fips or loc_label, max_len=18).upper().replace("-", "")
    staff_code = f"HRSA-{code_seed}"[:32]
    email_slug = _clean_slug(f"{fips or ''}-{county}-{state}-{facility}", max_len=36)
    email = f"hrsa.{email_slug}@staffline.local"
    department = (discipline or f"{state or 'Regional'} Operations").strip()[:100]
    if len(department) < 2:
        department = "Workforce Operations"
    job_role = (
        f"{discipline} Coordinator".strip() if discipline else "Regional Workforce Coordinator"
    )[:100]
    note = f"Derived from public HRSA/CMS aggregate row ({loc_label}) — synthetic Staffline demo record."
    return email, full_name, staff_code, department, job_role, note


def _extract_generic_tabular_fallback(
    raw: dict[str, str],
    sample_keys: list[str],
    idx: int,
) -> tuple[str, str, str, str, str, str] | None:
    non_empty: list[tuple[str, str]] = []
    for k in sample_keys[:25]:
        v = raw.get(k)
        if v is not None and str(v).strip():
            non_empty.append((k.strip(), str(v).strip()))
    if not non_empty:
        return None
    text_vals = [v for _, v in non_empty if any(ch.isalpha() for ch in v)]
    primary_label = (text_vals[0] if text_vals else non_empty[0][1])[:120]
    dept_cand = text_vals[1] if len(text_vals) > 1 else (non_empty[0][0] or "Operations")
    department = (dept_cand if len(dept_cand) >= 2 else "Workforce Operations")[:100]
    job_role = (text_vals[2] if len(text_vals) > 2 else "Imported Workforce Role")[:100]
    fingerprint = hashlib.sha1(
        "|".join(f"{k}={v}" for k, v in non_empty[:8]).encode("utf-8")
    ).hexdigest()[:10]
    staff_code = f"IMP-{fingerprint[:8].upper()}"
    email = f"imp.{fingerprint}@staffline.local"
    full_name = f"{primary_label}"[:150]
    summary_pairs = ", ".join(f"{k}={v[:32]}" for k, v in non_empty[:3])
    note = f"Imported from tabular file row {idx} ({summary_pairs})"
    return email, full_name, staff_code, department, job_role, note


def _build_google_form_preview_rows(
    db: Session,
    raw_rows: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], dict[str, int], list[str]]:
    cred_types = list(
        db.scalars(
            select(CredentialType)
            .where(CredentialType.is_active.is_(True))
            .order_by(CredentialType.code.asc())
        ).all()
    )
    cred_by_code = {c.code.upper(): c for c in cred_types}
    cred_by_name = {c.name.lower(): c for c in cred_types}
    required_codes = [c.code for c in cred_types if c.is_required_for_readiness]
    available_codes = [c.code for c in cred_types]

    existing_staff = list(db.scalars(select(StaffProfile)).all())
    by_email = {s.work_email.lower(): s for s in existing_staff}
    by_code = {s.staff_code.upper(): s for s in existing_staff}

    active_creds_by_staff: dict[int, set[str]] = {}
    for sc in db.scalars(
        select(StaffCredential).where(
            StaffCredential.verification_status.in_(
                [
                    CredentialStatus.PENDING,
                    CredentialStatus.UNDER_REVIEW,
                    CredentialStatus.VERIFIED,
                ]
            )
        )
    ).all():
        ct = next((c for c in cred_types if c.id == sc.credential_type_id), None)
        if ct:
            active_creds_by_staff.setdefault(sc.staff_id, set()).add(ct.code)

    sample_keys = list(raw_rows[0].keys()) if raw_rows else []
    std_map = _resolve_header_map(sample_keys, _GFORM_ALIASES)
    pub_map = _resolve_header_map(sample_keys, _PUBLIC_WORKFORCE_ALIASES)

    def _fast_field(raw: dict[str, str], field: str) -> str:
        orig_key = std_map.get(field)
        if not orig_key:
            return ""
        val = raw.get(orig_key)
        return val.strip() if val is not None else ""

    category_counts: dict[str, int] = {
        "NEW_APPLICANT_ONBOARDING": 0,
        "EXISTING_STAFF_CREDENTIAL_ASSIGNMENT": 0,
        "EXISTING_STAFF_PROFILE_UPDATE": 0,
        "NO_ACTION_ALREADY_UP_TO_DATE": 0,
        "INVALID": 0,
    }
    parsed_rows: list[dict[str, Any]] = []
    seen_emails_new: set[str] = set()
    seen_codes_new: set[str] = set()
    next_seq = len(existing_staff) + 1

    for idx, raw in enumerate(raw_rows, start=2):
        email = _fast_field(raw, "work_email").lower()
        full_name = _fast_field(raw, "full_name")
        staff_code = _fast_field(raw, "staff_code").upper()
        department = _fast_field(raw, "department")
        job_role = _fast_field(raw, "job_role")
        raw_cred = _fast_field(raw, "credential_code")
        notes = _fast_field(raw, "notes") or None

        if not email or "@" not in email or not full_name:
            pub = _extract_public_workforce_fallback(raw, pub_map, idx)
            if pub is not None:
                p_email, p_name, p_code, p_dept, p_role, p_note = pub
                email = email if (email and "@" in email) else p_email
                full_name = full_name or p_name
                staff_code = staff_code or p_code
                department = department or p_dept
                job_role = job_role or p_role
                notes = notes or p_note
            elif std_map.get("work_email") is None:
                gen = _extract_generic_tabular_fallback(raw, sample_keys, idx)
                if gen is not None:
                    g_email, g_name, g_code, g_dept, g_role, g_note = gen
                    email = email if (email and "@" in email) else g_email
                    full_name = full_name or g_name
                    staff_code = staff_code or g_code
                    department = department or g_dept
                    job_role = job_role or g_role
                    notes = notes or g_note

        department = department or "Emergency"
        job_role = job_role or "Clinical Staff"

        if not email or "@" not in email or not full_name:
            category_counts["INVALID"] += 1
            parsed_rows.append(
                {
                    "row_number": idx,
                    "work_email": email,
                    "full_name": full_name,
                    "staff_code": staff_code,
                    "department": department,
                    "job_role": job_role,
                    "category": "INVALID",
                    "existing_staff_id": None,
                    "assigned_credentials": [],
                    "notes": notes,
                    "valid": False,
                    "error": "Missing valid Email Address or Full Name.",
                }
            )
            continue

        requested_codes: list[str] = []
        if raw_cred:
            for token in [t.strip() for t in raw_cred.split(",") if t.strip()]:
                ct = cred_by_code.get(token.upper()) or cred_by_name.get(token.lower())
                if ct and ct.code not in requested_codes:
                    requested_codes.append(ct.code)

        matched = by_email.get(email) or (by_code.get(staff_code) if staff_code else None)
        if matched is None:
            if email in seen_emails_new:
                category_counts["INVALID"] += 1
                parsed_rows.append(
                    {
                        "row_number": idx,
                        "work_email": email,
                        "full_name": full_name,
                        "staff_code": staff_code,
                        "department": department,
                        "job_role": job_role,
                        "category": "INVALID",
                        "existing_staff_id": None,
                        "assigned_credentials": [],
                        "notes": notes,
                        "valid": False,
                        "error": f"Duplicate new applicant email '{email}' in CSV.",
                    }
                )
                continue
            seen_emails_new.add(email)

            if not staff_code or staff_code in by_code or staff_code in seen_codes_new:
                while (
                    f"STF-GF{next_seq:03d}" in by_code or f"STF-GF{next_seq:03d}" in seen_codes_new
                ):
                    next_seq += 1
                staff_code = f"STF-GF{next_seq:03d}"
                next_seq += 1
            seen_codes_new.add(staff_code)

            assigned = list(dict.fromkeys(required_codes + requested_codes))
            category = "NEW_APPLICANT_ONBOARDING"
            category_counts[category] += 1
            parsed_rows.append(
                {
                    "row_number": idx,
                    "work_email": email,
                    "full_name": full_name,
                    "staff_code": staff_code,
                    "department": department,
                    "job_role": job_role,
                    "category": category,
                    "existing_staff_id": None,
                    "assigned_credentials": assigned,
                    "notes": notes,
                    "valid": True,
                    "error": None,
                }
            )
            continue

        # Existing staff member: assign ONLY non-existing credentials/tasks
        already_active = active_creds_by_staff.get(matched.id, set())
        candidate_codes = list(dict.fromkeys(required_codes + requested_codes))
        missing_codes = [c for c in candidate_codes if c not in already_active]
        profile_changed = department != matched.department or job_role != matched.job_role

        if missing_codes:
            category = "EXISTING_STAFF_CREDENTIAL_ASSIGNMENT"
        elif profile_changed:
            category = "EXISTING_STAFF_PROFILE_UPDATE"
        else:
            category = "NO_ACTION_ALREADY_UP_TO_DATE"

        category_counts[category] += 1
        parsed_rows.append(
            {
                "row_number": idx,
                "work_email": matched.work_email,
                "full_name": matched.full_name,
                "staff_code": matched.staff_code,
                "department": department,
                "job_role": job_role,
                "category": category,
                "existing_staff_id": matched.id,
                "assigned_credentials": missing_codes,
                "notes": notes,
                "valid": True,
                "error": None,
            }
        )

    return parsed_rows, category_counts, available_codes


def preview_google_form_csv(
    db: Session,
    *,
    actor: StaffProfile,
    filename: str,
    raw_bytes: bytes,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    raw_rows = _parse_any_tabular_rows(raw_bytes, filename)
    parsed_rows, category_counts, available_codes = _build_google_form_preview_rows(db, raw_rows)
    invalid_count = category_counts["INVALID"]
    valid_count = len(parsed_rows) - invalid_count

    job = DataImportJob(
        import_uid=uuid4().hex,
        dataset_type=DataImportDataset.GOOGLE_FORM_SUBMISSIONS,
        idempotency_key=idempotency_key,
        source_checksum=checksum,
        filename=filename[:255],
        status=DataImportStatus.PREVIEWED,
        total_rows=len(raw_rows),
        valid_rows=valid_count,
        invalid_rows=invalid_count,
        inserted_rows=0,
        skipped_duplicates=0,
        error_report_json=json.dumps(
            [{"row": r["row_number"], "error": r["error"]} for r in parsed_rows if not r["valid"]][
                :100
            ]
        ),
        created_by_id=actor.id,
    )
    db.add(job)
    record_audit_event(
        db,
        actor=actor,
        action="GOOGLE_FORM_PREVIEWED",
        entity_type="data_import_job",
        entity_id=job.import_uid,
        summary=f"Previewed Google Form CSV ({valid_count} valid, {invalid_count} invalid).",
        details=category_counts,
    )
    db.commit()
    db.refresh(job)
    return {
        "import_uid": job.import_uid,
        "filename": job.filename,
        "status": job.status.value,
        "total_rows": job.total_rows,
        "valid_rows": job.valid_rows,
        "invalid_rows": job.invalid_rows,
        "category_summary": category_counts,
        "available_credential_codes": available_codes,
        "rows": parsed_rows[:250],
    }


def apply_google_form_csv(
    db: Session,
    *,
    actor: StaffProfile,
    filename: str,
    raw_bytes: bytes,
    overrides: list[dict[str, Any]] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    if idempotency_key:
        existing = db.scalar(
            select(DataImportJob).where(DataImportJob.idempotency_key == idempotency_key)
        )
        if existing is not None and existing.status == DataImportStatus.APPLIED:
            return {
                "import_uid": existing.import_uid,
                "status": existing.status.value,
                "total_rows": existing.total_rows,
                "new_staff_created": existing.inserted_rows,
                "existing_staff_updated": 0,
                "credentials_assigned": 0,
                "skipped_rows": existing.skipped_duplicates,
                "category_summary": {},
            }

    raw_rows = _parse_any_tabular_rows(raw_bytes, filename)
    parsed_rows, category_counts, _ = _build_google_form_preview_rows(db, raw_rows)
    override_map = {int(o["row_number"]): o for o in (overrides or []) if "row_number" in o}

    cred_types = {
        c.code: c
        for c in db.scalars(select(CredentialType).where(CredentialType.is_active.is_(True))).all()
    }
    existing_cred_pairs: set[tuple[int, int]] = set(
        db.execute(
            select(StaffCredential.staff_id, StaffCredential.credential_type_id).where(
                StaffCredential.verification_status.in_(
                    [
                        CredentialStatus.PENDING,
                        CredentialStatus.UNDER_REVIEW,
                        CredentialStatus.VERIFIED,
                    ]
                )
            )
        ).all()
    )
    now = datetime.now(UTC)
    today = now.date()
    default_pw_hash = hash_password("StafflineImport2026!")

    new_staff_created = 0
    existing_staff_updated = 0
    credentials_assigned = 0
    skipped_rows = 0

    pending_new_items: list[tuple[StaffProfile, dict[str, Any], list[str]]] = []
    pending_existing_items: list[tuple[StaffProfile, dict[str, Any], list[str]]] = []

    for row in parsed_rows:
        ov = override_map.get(row["row_number"], {})
        if not row["valid"] or ov.get("skip"):
            skipped_rows += 1
            continue

        target_dept = (ov.get("department") or row["department"]).strip()
        target_role = (ov.get("job_role") or row["job_role"]).strip()
        target_cat = ov.get("category") or row["category"]
        target_creds = (
            list(ov["assigned_credentials"])
            if "assigned_credentials" in ov and isinstance(ov["assigned_credentials"], list)
            else list(row["assigned_credentials"])
        )

        if target_cat == "NO_ACTION_ALREADY_UP_TO_DATE" and not target_creds:
            skipped_rows += 1
            continue

        if row["existing_staff_id"] is not None:
            staff = db.get(StaffProfile, row["existing_staff_id"])
            if staff is None:
                skipped_rows += 1
                continue
            if staff.department != target_dept or staff.job_role != target_role:
                staff.department = target_dept
                staff.job_role = target_role
                sync_staff_scd2(db, staff, effective_at=now)
                existing_staff_updated += 1
            pending_existing_items.append((staff, row, target_creds))
        else:
            staff = StaffProfile(
                staff_code=row["staff_code"],
                full_name=row["full_name"],
                work_email=row["work_email"],
                department=target_dept,
                job_role=target_role,
                employment_status=EmploymentStatus.ACTIVE,
                role=StaffRole.STAFF,
                password_hash=default_pw_hash,
            )
            pending_new_items.append((staff, row, target_creds))

    # Batch-flush new staff profiles in chunks of 500 to avoid thousands of SQL round-trips
    for start in range(0, len(pending_new_items), 500):
        chunk = pending_new_items[start : start + 500]
        db.add_all([item[0] for item in chunk])
        db.flush()
        new_staff_created += len(chunk)
        db.add_all(
            [
                DimStaffHistory(
                    staff_id=st.id,
                    staff_code=st.staff_code,
                    full_name=st.full_name,
                    work_email=st.work_email,
                    department=st.department,
                    job_role=st.job_role,
                    employment_status=st.employment_status.value,
                    role=st.role.value,
                    record_hash=compute_staff_attribute_hash(st),
                    effective_from=now,
                    effective_to=None,
                    is_current=True,
                )
                for st, _, _ in chunk
            ]
        )

    new_creds_to_insert: list[StaffCredential] = []
    for staff, row, target_creds in pending_new_items + pending_existing_items:
        for code in target_creds:
            ct = cred_types.get(code)
            if ct is None:
                continue
            pair = (staff.id, ct.id)
            if pair in existing_cred_pairs:
                continue
            existing_cred_pairs.add(pair)
            exp_date = (
                today + timedelta(days=ct.validity_period_days)
                if ct.requires_expiry_date and ct.validity_period_days
                else None
            )
            new_creds_to_insert.append(
                StaffCredential(
                    staff_id=staff.id,
                    credential_type_id=ct.id,
                    issue_date=today,
                    expiry_date=exp_date,
                    verification_status=CredentialStatus.PENDING,
                    notes=row["notes"] or "Auto-assigned from tabular submission",
                )
            )
            credentials_assigned += 1

    if new_creds_to_insert:
        db.add_all(new_creds_to_insert)

    job = DataImportJob(
        import_uid=uuid4().hex,
        dataset_type=DataImportDataset.GOOGLE_FORM_SUBMISSIONS,
        idempotency_key=idempotency_key,
        source_checksum=checksum,
        filename=filename[:255],
        status=DataImportStatus.APPLIED,
        total_rows=len(raw_rows),
        valid_rows=len(raw_rows) - category_counts["INVALID"],
        invalid_rows=category_counts["INVALID"],
        inserted_rows=new_staff_created,
        skipped_duplicates=skipped_rows,
        error_report_json=json.dumps([]),
        created_by_id=actor.id,
        applied_at=now,
    )
    db.add(job)
    record_audit_event(
        db,
        actor=actor,
        action="GOOGLE_FORM_APPLIED",
        entity_type="data_import_job",
        entity_id=job.import_uid,
        summary=(
            f"Applied Google Form CSV: {new_staff_created} new staff, "
            f"{existing_staff_updated} updated, {credentials_assigned} non-existing credentials assigned."
        ),
        details=category_counts,
    )
    db.commit()
    db.refresh(job)
    return {
        "import_uid": job.import_uid,
        "status": job.status.value,
        "total_rows": job.total_rows,
        "new_staff_created": new_staff_created,
        "existing_staff_updated": existing_staff_updated,
        "credentials_assigned": credentials_assigned,
        "skipped_rows": skipped_rows,
        "category_summary": category_counts,
    }
