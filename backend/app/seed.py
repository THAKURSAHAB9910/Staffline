import hashlib
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import (
    CredentialStatus,
    CredentialType,
    EmploymentStatus,
    LeaveEntitlement,
    LeaveType,
    PolicyDocument,
    PolicyProcessingStatus,
    PolicySourceType,
    PolicyVersion,
    PolicyVersionStatus,
    PolicyVisibilityScope,
    Shift,
    ShiftStatus,
    StaffCredential,
    StaffProfile,
    StaffRole,
)
from app.routers.policies import _process_version_pipeline
from app.security import hash_password
from app.services.audit import record_audit_event

SYNTHETIC_PASSWORD = "StafflineDemo2026!"


def _create_synthetic_doc(label: str) -> tuple[str, str, str, int, str]:
    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    content = (
        f"SYNTHETIC DEMO DOCUMENT - NOT REAL DATA\n"
        f"Label: {label}\n"
        f"Generated: {datetime.now(UTC).isoformat()}\n"
    ).encode()
    storage_key = f"{uuid4().hex}.txt"
    (settings.upload_path / storage_key).write_bytes(content)
    sha256 = hashlib.sha256(content).hexdigest()
    return f"{label.lower().replace(' ', '_')}.txt", storage_key, "text/plain", len(content), sha256


def seed_database(db: Session) -> None:
    if db.scalar(select(StaffProfile.id).limit(1)) is not None:
        return

    today = datetime.now(UTC).date()

    staff_records = [
        StaffProfile(
            staff_code="STF-0001",
            full_name="Synthetic Admin (Demo)",
            work_email="admin@staffline.local",
            department="Operations",
            job_role="Workforce Compliance Administrator",
            employment_status=EmploymentStatus.ACTIVE,
            role=StaffRole.ADMIN,
            password_hash=hash_password(SYNTHETIC_PASSWORD),
        ),
        StaffProfile(
            staff_code="STF-1001",
            full_name="Synthetic ED Manager (Demo)",
            work_email="manager.ed@staffline.local",
            department="Emergency",
            job_role="Emergency Department Nurse Manager",
            employment_status=EmploymentStatus.ACTIVE,
            role=StaffRole.MANAGER,
            password_hash=hash_password(SYNTHETIC_PASSWORD),
        ),
        StaffProfile(
            staff_code="STF-1002",
            full_name="Synthetic ICU Manager (Demo)",
            work_email="manager.icu@staffline.local",
            department="ICU",
            job_role="ICU Operations Manager",
            employment_status=EmploymentStatus.ACTIVE,
            role=StaffRole.MANAGER,
            password_hash=hash_password(SYNTHETIC_PASSWORD),
        ),
        StaffProfile(
            staff_code="STF-2001",
            full_name="Synthetic Nurse One (Demo)",
            work_email="nurse.ed1@staffline.local",
            department="Emergency",
            job_role="Registered Nurse",
            employment_status=EmploymentStatus.ACTIVE,
            role=StaffRole.STAFF,
            password_hash=hash_password(SYNTHETIC_PASSWORD),
        ),
        StaffProfile(
            staff_code="STF-2002",
            full_name="Synthetic Nurse Two (Demo)",
            work_email="nurse.ed2@staffline.local",
            department="Emergency",
            job_role="Triage Nurse",
            employment_status=EmploymentStatus.ACTIVE,
            role=StaffRole.STAFF,
            password_hash=hash_password(SYNTHETIC_PASSWORD),
        ),
        StaffProfile(
            staff_code="STF-3001",
            full_name="Synthetic ICU Tech (Demo)",
            work_email="tech.icu1@staffline.local",
            department="ICU",
            job_role="Critical Care Technician",
            employment_status=EmploymentStatus.ON_LEAVE,
            role=StaffRole.STAFF,
            password_hash=hash_password(SYNTHETIC_PASSWORD),
        ),
    ]
    db.add_all(staff_records)
    db.flush()

    by_code = {s.staff_code: s for s in staff_records}

    cred_types = [
        CredentialType(
            code="RN_LICENSE",
            name="State Nursing License",
            category="Licensure",
            description="Active state nursing licensure required for clinical patient-care roles.",
            requires_verification=True,
            is_required_for_readiness=True,
            validity_period_days=730,
            requires_expiry_date=True,
            is_active=True,
        ),
        CredentialType(
            code="BLS_CERT",
            name="Basic Life Support (BLS)",
            category="Clinical Certification",
            description="Current Basic Life Support certification for healthcare providers.",
            requires_verification=True,
            is_required_for_readiness=True,
            validity_period_days=730,
            requires_expiry_date=True,
            is_active=True,
        ),
        CredentialType(
            code="ACLS_CERT",
            name="Advanced Cardiac Life Support (ACLS)",
            category="Clinical Certification",
            description="Advanced cardiac life support certification for acute care units.",
            requires_verification=True,
            is_required_for_readiness=False,
            validity_period_days=730,
            requires_expiry_date=True,
            is_active=True,
        ),
        CredentialType(
            code="HIPAA_TRAINING",
            name="Annual Privacy & Compliance Training",
            category="Compliance",
            description="Annual workforce privacy and operational compliance attestation.",
            requires_verification=False,
            is_required_for_readiness=True,
            validity_period_days=365,
            requires_expiry_date=True,
            is_active=True,
        ),
    ]
    db.add_all(cred_types)
    db.flush()
    ctypes = {c.code: c for c in cred_types}

    doc1 = _create_synthetic_doc("Synthetic RN License ED1")
    doc2 = _create_synthetic_doc("Synthetic BLS Cert ED1")
    doc3 = _create_synthetic_doc("Synthetic RN License ED2")
    doc4 = _create_synthetic_doc("Synthetic BLS Expired ICU1")

    ed_manager = by_code["STF-1001"]
    nurse_ed1 = by_code["STF-2001"]
    nurse_ed2 = by_code["STF-2002"]
    tech_icu1 = by_code["STF-3001"]

    seeded_creds = [
        StaffCredential(
            staff_id=nurse_ed1.id,
            credential_type_id=ctypes["RN_LICENSE"].id,
            issue_date=today - timedelta(days=120),
            expiry_date=today + timedelta(days=610),
            submission_status="SUBMITTED",
            verification_status=CredentialStatus.VERIFIED,
            verified_by_id=ed_manager.id,
            verified_at=datetime.now(UTC) - timedelta(days=118),
            source_document_original_name=doc1[0],
            source_document_storage_key=doc1[1],
            source_document_content_type=doc1[2],
            source_document_size_bytes=doc1[3],
            source_document_sha256=doc1[4],
        ),
        StaffCredential(
            staff_id=nurse_ed1.id,
            credential_type_id=ctypes["BLS_CERT"].id,
            issue_date=today - timedelta(days=10),
            expiry_date=today + timedelta(days=720),
            submission_status="SUBMITTED",
            verification_status=CredentialStatus.PENDING,
            source_document_original_name=doc2[0],
            source_document_storage_key=doc2[1],
            source_document_content_type=doc2[2],
            source_document_size_bytes=doc2[3],
            source_document_sha256=doc2[4],
        ),
        StaffCredential(
            staff_id=nurse_ed2.id,
            credential_type_id=ctypes["RN_LICENSE"].id,
            issue_date=today - timedelta(days=30),
            expiry_date=today + timedelta(days=700),
            submission_status="SUBMITTED",
            verification_status=CredentialStatus.REJECTED,
            verified_by_id=ed_manager.id,
            verified_at=datetime.now(UTC) - timedelta(days=5),
            rejection_reason="Uploaded scan is cropped; please resubmit full license document.",
            source_document_original_name=doc3[0],
            source_document_storage_key=doc3[1],
            source_document_content_type=doc3[2],
            source_document_size_bytes=doc3[3],
            source_document_sha256=doc3[4],
        ),
        StaffCredential(
            staff_id=tech_icu1.id,
            credential_type_id=ctypes["BLS_CERT"].id,
            issue_date=date(today.year - 2, 1, 15),
            expiry_date=today - timedelta(days=14),
            submission_status="SUBMITTED",
            verification_status=CredentialStatus.VERIFIED,
            verified_by_id=by_code["STF-1002"].id,
            verified_at=datetime.now(UTC) - timedelta(days=365),
            source_document_original_name=doc4[0],
            source_document_storage_key=doc4[1],
            source_document_content_type=doc4[2],
            source_document_size_bytes=doc4[3],
            source_document_sha256=doc4[4],
        ),
    ]
    db.add_all(seeded_creds)
    db.flush()

    # Seed policy documents (distinguishing public-domain attribution vs synthetic samples)
    policy_specs = [
        (
            PolicyDocument(
                code="POL-CDC-HYGIENE",
                title="Healthcare Hand Hygiene & Standard Precautions Summary",
                category="Infection Control",
                description="Core hand hygiene and standard precautions guidance adapted from CDC public-domain healthcare infection control guidance.",
                visibility_scope=PolicyVisibilityScope.ALL_STAFF,
                department=None,
                source_type=PolicySourceType.PUBLIC_ATTRIBUTION,
                source_attribution="Centers for Disease Control and Prevention (CDC) — Guideline for Hand Hygiene in Health-Care Settings",
                license_info="Public Domain (U.S. Government Work)",
                created_by_id=by_code["STF-0001"].id,
            ),
            "cdc_hand_hygiene_summary.txt",
            (
                "# Section 1: Alcohol-Based Hand Rub\n"
                "Healthcare personnel should use an alcohol-based hand rub for routine decontamination of hands "
                "before having direct contact with patients, before donning sterile gloves, and after contact "
                "with a patient's intact skin or medical equipment.\n\n"
                "# Section 2: Soap and Water Indications\n"
                "Wash hands with soap and water when hands are visibly soiled, contaminated with blood or body "
                "fluids, or after caring for patients with suspected or confirmed Clostridioides difficile.\n"
            ),
        ),
        (
            PolicyDocument(
                code="POL-ED-CRED-SOP",
                title="Emergency Department Credential Renewal Procedure (Synthetic Sample)",
                category="Workforce Compliance",
                description="Synthetic sample department procedure describing credential renewal timelines for Emergency Department staff.",
                visibility_scope=PolicyVisibilityScope.DEPARTMENT,
                department="Emergency",
                source_type=PolicySourceType.SYNTHETIC_SAMPLE,
                source_attribution="Staffline Synthetic Demonstration Policy",
                license_info="Synthetic Sample — Demonstration Only",
                created_by_id=by_code["STF-0001"].id,
            ),
            "ed_credential_renewal_sample.txt",
            (
                "# Section 1: Renewal Lead Time\n"
                "Emergency Department nursing staff must upload renewed BLS and RN licensure evidence at least "
                "30 days prior to the recorded expiry date.\n\n"
                "# Section 2: Verification Escalation\n"
                "Submitted credentials remain in PENDING status until an authorized Emergency Department "
                "manager completes review and records verification.\n"
            ),
        ),
        (
            PolicyDocument(
                code="POL-MGR-AUDIT-SOP",
                title="Manager Credential Audit & Escalation Guide (Synthetic Sample)",
                category="Management Operations",
                description="Synthetic sample manager-only guide for reviewing rejected or expired staff credentials.",
                visibility_scope=PolicyVisibilityScope.MANAGERS_ONLY,
                department=None,
                source_type=PolicySourceType.SYNTHETIC_SAMPLE,
                source_attribution="Staffline Synthetic Demonstration Policy",
                license_info="Synthetic Sample — Demonstration Only",
                created_by_id=by_code["STF-0001"].id,
            ),
            "manager_audit_guide_sample.txt",
            (
                "# Section 1: Rejection Documentation\n"
                "Managers rejecting a credential submission must enter a clear, specific rejection reason "
                "explaining what corrective evidence is required.\n"
            ),
        ),
    ]

    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    for pdoc, fname, body in policy_specs:
        db.add(pdoc)
        db.flush()
        raw = body.encode("utf-8")
        key = f"{uuid4().hex}.txt"
        (settings.upload_path / key).write_bytes(raw)
        pver = PolicyVersion(
            document_id=pdoc.id,
            version_number=1,
            status=PolicyVersionStatus.ACTIVE,
            processing_status=PolicyProcessingStatus.PENDING,
            source_document_original_name=fname,
            source_document_storage_key=key,
            source_document_content_type="text/plain",
            source_document_size_bytes=len(raw),
            source_document_sha256=hashlib.sha256(raw).hexdigest(),
            uploaded_by_id=by_code["STF-0001"].id,
        )
        db.add(pver)
        db.flush()
        _process_version_pipeline(db, pver)

    # Seed leave types, sample entitlement, and upcoming synthetic shifts
    annual_leave = LeaveType(
        code="ANNUAL",
        name="Annual Paid Leave",
        description="Planned vacation or personal time off.",
        requires_document=False,
        is_active=True,
    )
    sick_leave = LeaveType(
        code="SICK",
        name="Medical / Sick Leave",
        description="Illness or medical appointment leave.",
        requires_document=True,
        is_active=True,
    )
    db.add_all([annual_leave, sick_leave])
    db.flush()

    db.add(
        LeaveEntitlement(
            staff_id=nurse_ed1.id,
            leave_type_id=annual_leave.id,
            year=today.year,
            total_days=15,
        )
    )

    shift_day_1 = today + timedelta(days=2)
    shift_day_2 = today + timedelta(days=3)
    past_shift_day = today - timedelta(days=1)
    db.add_all(
        [
            Shift(
                staff_id=nurse_ed1.id,
                department="Emergency",
                role_title="Registered Nurse",
                shift_date=past_shift_day,
                start_at=datetime(
                    past_shift_day.year,
                    past_shift_day.month,
                    past_shift_day.day,
                    7,
                    0,
                    tzinfo=UTC,
                ),
                end_at=datetime(
                    past_shift_day.year,
                    past_shift_day.month,
                    past_shift_day.day,
                    15,
                    30,
                    tzinfo=UTC,
                ),
                break_minutes=30,
                status=ShiftStatus.SCHEDULED,
                notes="Synthetic prior shift for timesheet demonstration.",
                created_by_id=ed_manager.id,
            ),
            Shift(
                staff_id=nurse_ed1.id,
                department="Emergency",
                role_title="Registered Nurse",
                shift_date=shift_day_1,
                start_at=datetime(
                    shift_day_1.year, shift_day_1.month, shift_day_1.day, 7, 0, tzinfo=UTC
                ),
                end_at=datetime(
                    shift_day_1.year,
                    shift_day_1.month,
                    shift_day_1.day,
                    19,
                    30,
                    tzinfo=UTC,
                ),
                break_minutes=30,
                status=ShiftStatus.SCHEDULED,
                notes="Synthetic day shift (Demo).",
                created_by_id=ed_manager.id,
            ),
            Shift(
                staff_id=nurse_ed2.id,
                department="Emergency",
                role_title="Triage Nurse",
                shift_date=shift_day_2,
                start_at=datetime(
                    shift_day_2.year, shift_day_2.month, shift_day_2.day, 19, 0, tzinfo=UTC
                ),
                end_at=datetime(
                    (shift_day_2 + timedelta(days=1)).year,
                    (shift_day_2 + timedelta(days=1)).month,
                    (shift_day_2 + timedelta(days=1)).day,
                    7,
                    30,
                    tzinfo=UTC,
                ),
                break_minutes=30,
                status=ShiftStatus.SCHEDULED,
                notes="Synthetic overnight triage shift (Demo).",
                created_by_id=ed_manager.id,
            ),
        ]
    )
    db.flush()

    record_audit_event(
        db,
        actor=by_code["STF-0001"],
        action="SYSTEM_SEEDED",
        entity_type="system",
        entity_id="seed",
        summary="Initialized synthetic demonstration workforce and credential records.",
        details={"staff_count": len(staff_records), "credential_type_count": len(cred_types)},
    )
    db.commit()

    from app.services.data_engineering import run_workforce_etl

    today = date.today()
    run_workforce_etl(
        db,
        actor=by_code["STF-0001"],
        start_date=today - timedelta(days=3),
        end_date=today + timedelta(days=3),
        trigger_type="SEED",
    )


if __name__ == "__main__":
    with SessionLocal() as session:
        seed_database(session)
    print("Synthetic seed completed.")
