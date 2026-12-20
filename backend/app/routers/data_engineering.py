import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DataImportDataset, DataImportJob, EtlRun, StaffProfile, StaffRole
from app.schemas import (
    DataContractOut,
    DataImportErrorOut,
    DataImportJobOut,
    EtlRunOut,
    EtlRunRequest,
    GoogleFormApplyOut,
    GoogleFormPreviewOut,
)
from app.security import require_roles
from app.services.data_engineering import (
    DATA_CONTRACTS,
    apply_csv_import,
    apply_google_form_csv,
    preview_csv_import,
    preview_google_form_csv,
    run_workforce_etl,
)

router = APIRouter(prefix="/api/data-engineering", tags=["Data Engineering"])

MAX_CSV_BYTES = 10 * 1024 * 1024


def _job_to_out(job: DataImportJob) -> DataImportJobOut:
    raw_errs = json.loads(job.error_report_json or "[]")
    return DataImportJobOut(
        import_uid=job.import_uid,
        dataset_type=job.dataset_type.value,
        idempotency_key=job.idempotency_key,
        source_checksum=job.source_checksum,
        filename=job.filename,
        status=job.status.value,
        total_rows=job.total_rows,
        valid_rows=job.valid_rows,
        invalid_rows=job.invalid_rows,
        inserted_rows=job.inserted_rows,
        skipped_duplicates=job.skipped_duplicates,
        created_at=job.created_at,
        applied_at=job.applied_at,
        errors=[DataImportErrorOut.model_validate(e) for e in raw_errs],
    )


@router.get("/contracts", response_model=list[DataContractOut])
def list_data_contracts(
    _current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN, StaffRole.MANAGER)),
) -> list[DataContractOut]:
    return [DataContractOut.model_validate(c) for c in DATA_CONTRACTS]


@router.get("/imports", response_model=list[DataImportJobOut])
def list_import_jobs(
    _current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> list[DataImportJobOut]:
    jobs = list(
        db.scalars(select(DataImportJob).order_by(DataImportJob.created_at.desc()).limit(50)).all()
    )
    return [_job_to_out(j) for j in jobs]


@router.post("/imports/preview", response_model=DataImportJobOut)
async def preview_import(
    dataset_type: DataImportDataset = Form(...),
    idempotency_key: str | None = Form(default=None),
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DataImportJobOut:
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="CSV file exceeds 2 MB limit.",
        )
    job, _ = preview_csv_import(
        db,
        actor=current_user,
        dataset_type=dataset_type,
        filename=file.filename or "import.csv",
        raw_bytes=raw_bytes,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
    )
    return _job_to_out(job)


@router.post("/imports/apply", response_model=DataImportJobOut)
async def apply_import(
    dataset_type: DataImportDataset = Form(...),
    idempotency_key: str | None = Form(default=None),
    allow_partial: bool = Form(default=False),
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DataImportJobOut:
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="CSV file exceeds 2 MB limit.",
        )
    job, _ = apply_csv_import(
        db,
        actor=current_user,
        dataset_type=dataset_type,
        filename=file.filename or "import.csv",
        raw_bytes=raw_bytes,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
        allow_partial=allow_partial,
    )
    return _job_to_out(job)


@router.get("/etl/runs", response_model=list[EtlRunOut])
def list_etl_runs(
    _current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN, StaffRole.MANAGER)),
    db: Session = Depends(get_db),
) -> list[EtlRunOut]:
    runs = list(db.scalars(select(EtlRun).order_by(EtlRun.started_at.desc()).limit(25)).all())
    return [EtlRunOut.model_validate(r) for r in runs]


@router.post("/etl/run", response_model=EtlRunOut)
def trigger_etl_run(
    payload: EtlRunRequest,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> EtlRunOut:
    run = run_workforce_etl(
        db,
        actor=current_user,
        start_date=payload.start_date,
        end_date=payload.end_date,
        trigger_type="MANUAL",
        simulate_failure_department=payload.simulate_failure_department,
    )
    return EtlRunOut.model_validate(run)


@router.post("/forms/preview", response_model=GoogleFormPreviewOut)
async def preview_google_form_import(
    idempotency_key: str | None = Form(default=None),
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> GoogleFormPreviewOut:
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="CSV file exceeds 2 MB limit.",
        )
    res = preview_google_form_csv(
        db,
        actor=current_user,
        filename=file.filename or "google_form.csv",
        raw_bytes=raw_bytes,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
    )
    return GoogleFormPreviewOut.model_validate(res)


@router.post("/forms/apply", response_model=GoogleFormApplyOut)
async def apply_google_form_import(
    idempotency_key: str | None = Form(default=None),
    overrides_json: str | None = Form(default=None),
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> GoogleFormApplyOut:
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="CSV file exceeds 2 MB limit.",
        )
    parsed_overrides: list[dict] | None = None
    if overrides_json:
        try:
            loaded = json.loads(overrides_json)
            if not isinstance(loaded, list):
                raise ValueError("overrides_json must be a JSON array.")
            parsed_overrides = loaded
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid overrides_json: {exc}",
            ) from exc
    res = apply_google_form_csv(
        db,
        actor=current_user,
        filename=file.filename or "google_form.csv",
        raw_bytes=raw_bytes,
        overrides=parsed_overrides,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
    )
    return GoogleFormApplyOut.model_validate(res)
