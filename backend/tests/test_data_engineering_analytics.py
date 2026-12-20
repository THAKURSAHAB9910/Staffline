from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import (
    AnalyticsDepartmentDaily,
    AuditLog,
    CredentialStatus,
    CredentialType,
    DimStaffHistory,
    EtlRunStatus,
    Shift,
    ShiftStatus,
    StaffCredential,
    StaffProfile,
    Timesheet,
    TimesheetStatus,
)
from app.services.data_engineering import ShiftImportRowContract, StaffImportRowContract
from tests.conftest import auth_headers


def test_data_contracts_and_csv_import_lifecycle(client: TestClient, db, actors):
    admin = actors["admin"]
    staff_ed1 = actors["staff_ed1"]

    # Non-admin cannot access data-engineering import endpoints
    denied = client.get("/api/data-engineering/imports", headers=auth_headers(staff_ed1))
    assert denied.status_code == 403

    contracts = client.get("/api/data-engineering/contracts", headers=auth_headers(admin))
    assert contracts.status_code == 200
    assert {c["dataset_type"] for c in contracts.json()} == {
        "STAFF_PROFILES",
        "SHIFTS",
        "GOOGLE_FORM_SUBMISSIONS",
    }

    # Direct Pydantic contract checks
    valid_staff = StaffImportRowContract(
        staff_code=" stf-9001 ",
        full_name="Contract Nurse",
        work_email="Contract.Nurse@Staffline.Local",
        department="Emergency",
        job_role="Registered Nurse",
    )
    assert valid_staff.staff_code == "STF-9001"
    assert valid_staff.work_email == "contract.nurse@staffline.local"

    # Preview invalid CSV (duplicate email + bad email + valid row)
    mixed_csv = (
        b"staff_code,full_name,work_email,department,job_role\n"
        b"STF-8801,New ED Nurse,new.ed@test.local,Emergency,Registered Nurse\n"
        b"STF-8802,Bad Email,not-an-email,Emergency,Registered Nurse\n"
        b"STF-ED1,Dup Code,dup@test.local,Emergency,Registered Nurse\n"
    )

    preview = client.post(
        "/api/data-engineering/imports/preview",
        headers=auth_headers(admin),
        data={"dataset_type": "STAFF_PROFILES"},
        files={"file": ("staff.csv", mixed_csv, "text/csv")},
    )
    assert preview.status_code == 200
    p_body = preview.json()
    assert p_body["status"] == "PREVIEWED"
    assert p_body["total_rows"] == 3
    assert p_body["valid_rows"] == 1
    assert p_body["invalid_rows"] == 2
    assert db.scalar(select(StaffProfile).where(StaffProfile.staff_code == "STF-8801")) is None

    # Strict apply rejects invalid CSV without mutating DB
    strict_fail = client.post(
        "/api/data-engineering/imports/apply",
        headers=auth_headers(admin),
        data={"dataset_type": "STAFF_PROFILES", "allow_partial": "false"},
        files={"file": ("staff.csv", mixed_csv, "text/csv")},
    )
    assert strict_fail.status_code == 422
    assert db.scalar(select(StaffProfile).where(StaffProfile.staff_code == "STF-8801")) is None

    # Partial apply inserts valid row and creates SCD2 record, with idempotent retry
    partial_ok = client.post(
        "/api/data-engineering/imports/apply",
        headers=auth_headers(admin),
        data={
            "dataset_type": "STAFF_PROFILES",
            "allow_partial": "true",
            "idempotency_key": "batch-staff-001",
        },
        files={"file": ("staff.csv", mixed_csv, "text/csv")},
    )
    assert partial_ok.status_code == 200
    assert partial_ok.json()["inserted_rows"] == 1
    imported_staff = db.scalar(select(StaffProfile).where(StaffProfile.staff_code == "STF-8801"))
    assert imported_staff is not None
    assert (
        db.scalar(
            select(DimStaffHistory).where(
                DimStaffHistory.staff_id == imported_staff.id,
                DimStaffHistory.is_current.is_(True),
            )
        )
        is not None
    )

    # Idempotent retry returns same job without duplicating
    retry = client.post(
        "/api/data-engineering/imports/apply",
        headers=auth_headers(admin),
        data={
            "dataset_type": "STAFF_PROFILES",
            "allow_partial": "true",
            "idempotency_key": "batch-staff-001",
        },
        files={"file": ("staff.csv", mixed_csv, "text/csv")},
    )
    assert retry.status_code == 200
    assert retry.json()["import_uid"] == partial_ok.json()["import_uid"]

    # Shift import referential integrity & contract check
    now = datetime.now(UTC).replace(microsecond=0) + timedelta(days=10)
    shift_csv = (
        "staff_code,department,role_title,start_at,end_at,break_minutes\n"
        f"STF-8801,Emergency,Registered Nurse,{now.isoformat()},{(now + timedelta(hours=8)).isoformat()},30\n"
        f"UNKNOWN-99,Emergency,Registered Nurse,{now.isoformat()},{(now + timedelta(hours=8)).isoformat()},30\n"
    ).encode()
    shift_preview = client.post(
        "/api/data-engineering/imports/preview",
        headers=auth_headers(admin),
        data={"dataset_type": "SHIFTS"},
        files={"file": ("shifts.csv", shift_csv, "text/csv")},
    )
    assert shift_preview.status_code == 200
    assert shift_preview.json()["valid_rows"] == 1
    assert shift_preview.json()["invalid_rows"] == 1

    # Audit records exist
    actions = set(db.scalars(select(AuditLog.action)).all())
    assert "DATA_IMPORT_PREVIEWED" in actions
    assert "DATA_IMPORT_APPLIED" in actions
    assert ShiftImportRowContract is not None


def test_scd2_dimension_tracking_and_historical_reconstruction(client: TestClient, db, actors):
    admin = actors["admin"]
    staff_ed1 = actors["staff_ed1"]

    # Create a new staff member -> creates initial SCD2 row
    created = client.post(
        "/api/staff",
        headers=auth_headers(admin),
        json={
            "staff_code": "STF-SCD2",
            "full_name": "SCD2 Test Nurse",
            "work_email": "scd2.nurse@test.local",
            "department": "Emergency",
            "job_role": "Registered Nurse",
            "employment_status": "ACTIVE",
            "role": "STAFF",
            "password": "StafflineDemo2026!",
        },
    )
    assert created.status_code == 201
    staff_id = created.json()["id"]

    t_before_transfer = datetime.now(UTC)

    # Transfer staff from Emergency -> ICU
    updated = client.patch(
        f"/api/staff/{staff_id}",
        headers=auth_headers(admin),
        json={"department": "ICU", "job_role": "ICU Charge Nurse"},
    )
    assert updated.status_code == 200
    assert updated.json()["department"] == "ICU"

    rows = list(
        db.scalars(
            select(DimStaffHistory)
            .where(DimStaffHistory.staff_id == staff_id)
            .order_by(DimStaffHistory.history_id.asc())
        ).all()
    )
    assert len(rows) == 2
    assert rows[0].is_current is False
    assert rows[0].effective_to is not None
    assert rows[0].department == "Emergency"
    assert rows[1].is_current is True
    assert rows[1].effective_to is None
    assert rows[1].department == "ICU"

    # Reconstruct as_of before transfer -> shows Emergency
    past_hist = client.get(
        "/api/analytics/history/staff",
        headers=auth_headers(admin),
        params={"as_of": t_before_transfer.isoformat()},
    )
    assert past_hist.status_code == 200
    match = [r for r in past_hist.json() if r["staff_id"] == staff_id]
    assert len(match) == 1
    assert match[0]["department"] == "Emergency"
    assert staff_ed1.id != staff_id


def test_etl_partial_failure_recovery_and_analytics_rbac(client: TestClient, db, actors):
    admin = actors["admin"]
    mgr_ed = actors["mgr_ed"]
    staff_ed1 = actors["staff_ed1"]

    today = date.today()
    start_dt = datetime(today.year, today.month, today.day, 8, 0, tzinfo=UTC)
    end_dt = start_dt + timedelta(hours=8)  # 7.5 scheduled hours with 30m break

    sh = Shift(
        staff_id=staff_ed1.id,
        department="Emergency",
        role_title=staff_ed1.job_role,
        shift_date=today,
        start_at=start_dt,
        end_at=end_dt,
        break_minutes=30,
        status=ShiftStatus.COMPLETED,
    )
    db.add(sh)
    db.flush()

    ts = Timesheet(
        shift_id=sh.id,
        staff_id=staff_ed1.id,
        actual_start_at=start_dt,
        actual_end_at=end_dt + timedelta(hours=2),  # 9.5 recorded -> 2.0 overtime indicator hours
        break_minutes=30,
        status=TimesheetStatus.APPROVED,
    )
    db.add(ts)
    db.commit()

    # 1. Partial failure on ICU does not block Emergency ETL
    partial_run = client.post(
        "/api/data-engineering/etl/run",
        headers=auth_headers(admin),
        json={
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "simulate_failure_department": "ICU",
        },
    )
    assert partial_run.status_code == 200
    assert partial_run.json()["status"] == EtlRunStatus.PARTIAL.value
    assert partial_run.json()["failed_departments_count"] == 1
    assert partial_run.json()["rows_loaded"] >= 1

    # 2. Recovery full ETL run is idempotent (updates existing daily row, no duplicates)
    full_run = client.post(
        "/api/data-engineering/etl/run",
        headers=auth_headers(admin),
        json={"start_date": today.isoformat(), "end_date": today.isoformat()},
    )
    assert full_run.status_code == 200
    assert full_run.json()["status"] == EtlRunStatus.COMPLETED.value

    ed_snaps = list(
        db.scalars(
            select(AnalyticsDepartmentDaily).where(
                AnalyticsDepartmentDaily.snapshot_date == today,
                AnalyticsDepartmentDaily.department == "Emergency",
            )
        ).all()
    )
    assert len(ed_snaps) == 1
    assert ed_snaps[0].scheduled_hours == 7.5
    assert ed_snaps[0].recorded_hours == 9.5
    assert ed_snaps[0].overtime_indicator_hours == 2.0

    # 3. RBAC & department isolation on /api/analytics/overview
    staff_denied = client.get("/api/analytics/overview", headers=auth_headers(staff_ed1))
    assert staff_denied.status_code == 403

    mgr_cross_denied = client.get(
        "/api/analytics/overview",
        headers=auth_headers(mgr_ed),
        params={"department": "ICU"},
    )
    assert mgr_cross_denied.status_code == 403

    mgr_ok = client.get(
        "/api/analytics/overview",
        headers=auth_headers(mgr_ed),
        params={"start_date": today.isoformat(), "end_date": today.isoformat()},
    )
    assert mgr_ok.status_code == 200
    ov = mgr_ok.json()
    assert ov["scope_department"] == "Emergency"
    assert ov["has_historical_data"] is True
    assert ov["total_scheduled_hours"] == 7.5
    assert ov["total_recorded_hours"] == 9.5
    assert ov["total_overtime_indicator_hours"] == 2.0
    assert ov["avg_approval_turnaround_hours"] is None  # missing data != 0
    assert ov["last_etl_status"] == "COMPLETED"


def test_google_form_csv_categorization_auto_assignment_and_manual_overrides(
    client: TestClient, db, actors
):
    admin = actors["admin"]
    staff_ed1 = actors["staff_ed1"]

    # Create 2 required credential types, give staff_ed1 only one of them
    ct1 = CredentialType(
        code="GF_BLS",
        name="GF BLS",
        category="Clinical",
        description="Basic Life Support",
        requires_verification=True,
        is_required_for_readiness=True,
        validity_period_days=365,
        requires_expiry_date=True,
        is_active=True,
    )
    ct2 = CredentialType(
        code="GF_HIPAA",
        name="GF HIPAA",
        category="Compliance",
        description="HIPAA Privacy",
        requires_verification=True,
        is_required_for_readiness=True,
        validity_period_days=365,
        requires_expiry_date=True,
        is_active=True,
    )
    db.add_all([ct1, ct2])
    db.flush()
    db.add(
        StaffCredential(
            staff_id=staff_ed1.id,
            credential_type_id=ct1.id,
            issue_date=date.today(),
            expiry_date=date.today() + timedelta(days=365),
            verification_status=CredentialStatus.VERIFIED,
        )
    )
    db.commit()

    gform_csv = (
        "Timestamp,Email Address,Full Name,Department,Role,Credential,Notes\n"
        "2026-12-20 10:00:00,applicant.new@test.local,New Form Applicant,Emergency,Registered Nurse,,Applied via Google Form\n"
        f"2026-12-20 10:05:00,{staff_ed1.work_email},{staff_ed1.full_name},Emergency,Registered Nurse,,Missing HIPAA\n"
        "2026-12-20 10:10:00,,Missing Email,Emergency,Nurse,,Invalid\n"
    ).encode()

    prev = client.post(
        "/api/data-engineering/forms/preview",
        headers=auth_headers(admin),
        files={"file": ("responses.csv", gform_csv, "text/csv")},
    )
    assert prev.status_code == 200
    p_data = prev.json()
    assert p_data["category_summary"]["NEW_APPLICANT_ONBOARDING"] == 1
    assert p_data["category_summary"]["EXISTING_STAFF_CREDENTIAL_ASSIGNMENT"] == 1
    assert p_data["category_summary"]["INVALID"] == 1

    new_row = p_data["rows"][0]
    assert new_row["category"] == "NEW_APPLICANT_ONBOARDING"
    assert set(new_row["assigned_credentials"]) >= {"GF_BLS", "GF_HIPAA"}

    existing_row = p_data["rows"][1]
    assert existing_row["category"] == "EXISTING_STAFF_CREDENTIAL_ASSIGNMENT"
    # Existing staff already has GF_BLS verified, so only non-existing GF_HIPAA is auto-assigned
    assert "GF_BLS" not in existing_row["assigned_credentials"]
    assert "GF_HIPAA" in existing_row["assigned_credentials"]

    # Apply with manual override on row 2 (assign department ICU manually)
    import json

    applied = client.post(
        "/api/data-engineering/forms/apply",
        headers=auth_headers(admin),
        data={
            "overrides_json": json.dumps(
                [{"row_number": 2, "department": "ICU", "job_role": "ICU Nurse"}]
            )
        },
        files={"file": ("responses.csv", gform_csv, "text/csv")},
    )
    assert applied.status_code == 200
    a_data = applied.json()
    assert a_data["new_staff_created"] == 1
    assert a_data["credentials_assigned"] >= 3

    created_staff = db.scalar(
        select(StaffProfile).where(StaffProfile.work_email == "applicant.new@test.local")
    )
    assert created_staff is not None
    assert created_staff.department == "ICU"  # manual override applied
    assert created_staff.job_role == "ICU Nurse"


def test_hrsa_ahrf_and_hpsa_public_csv_ingestion(client: TestClient, db, actors):
    admin = actors["admin"]

    hrsa_csv = (
        b"fips_st_cnty,cnty_name,st_abbrev,md_nf_2022,rn_2022\n"
        b"01001,Autauga,AL,28,312\n"
        b"06037,Los Angeles,CA,34200,89500\n"
    )

    prev = client.post(
        "/api/data-engineering/forms/preview",
        headers=auth_headers(admin),
        files={"file": ("ahrfcy2024_sample.csv", hrsa_csv, "text/csv")},
    )
    assert prev.status_code == 200
    pdata = prev.json()
    assert pdata["valid_rows"] == 2
    assert pdata["category_summary"]["NEW_APPLICANT_ONBOARDING"] == 2
    assert pdata["rows"][0]["staff_code"] == "HRSA-01001"
    assert pdata["rows"][0]["work_email"].endswith("@staffline.local")

    applied = client.post(
        "/api/data-engineering/forms/apply",
        headers=auth_headers(admin),
        files={"file": ("ahrfcy2024_sample.csv", hrsa_csv, "text/csv")},
    )
    assert applied.status_code == 200
    assert applied.json()["new_staff_created"] == 2

    # Re-preview classifies imported HRSA records as existing instead of failing
    reprev = client.post(
        "/api/data-engineering/forms/preview",
        headers=auth_headers(admin),
        files={"file": ("ahrfcy2024_sample.csv", hrsa_csv, "text/csv")},
    )
    assert reprev.status_code == 200
    assert reprev.json()["category_summary"]["NEW_APPLICANT_ONBOARDING"] == 0


def test_universal_tabular_formats_5000_rows_xlsx_json_tsv_and_arbitrary_schema(
    client: TestClient, actors
):
    import io
    import json

    import openpyxl

    admin = actors["admin"]

    # 1. Semicolon CSV with cp1252 bytes & arbitrary column names (no email column)
    semi_bytes = "Clinic Name;Region;Specialty\nSaint-Ren\xe9 Clinic;North;Cardiology\n".encode(
        "cp1252"
    )
    semi_prev = client.post(
        "/api/data-engineering/forms/preview",
        headers=auth_headers(admin),
        files={"file": ("clinics.csv", semi_bytes, "text/csv")},
    )
    assert semi_prev.status_code == 200
    assert semi_prev.json()["valid_rows"] == 1
    assert semi_prev.json()["rows"][0]["staff_code"].startswith("IMP-")

    # 2. JSON array dataset
    json_bytes = json.dumps(
        [{"site": "Metro Urgent Care", "zone": "West", "focus": "Triage"}]
    ).encode()
    json_app = client.post(
        "/api/data-engineering/forms/apply",
        headers=auth_headers(admin),
        files={"file": ("sites.json", json_bytes, "application/json")},
    )
    assert json_app.status_code == 200
    assert json_app.json()["new_staff_created"] == 1

    # 3. Excel (.xlsx) dataset
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Provider", "Ward", "Role Title"])
    ws.append(["North Valley Hub", "Pediatrics", "Charge Nurse"])
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    xlsx_app = client.post(
        "/api/data-engineering/forms/apply",
        headers=auth_headers(admin),
        files={
            "file": (
                "roster.xlsx",
                xlsx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert xlsx_app.status_code == 200
    assert xlsx_app.json()["new_staff_created"] == 1

    # 4. Full 5,000-row batch apply works quickly; 5,001 rows rejected with 400
    tsv_5k = (
        "Email Address\tFull Name\tDepartment\tJob Role\n"
        + "\n".join(f"u{i}@staffline.local\tUser {i}\tEmergency\tRN" for i in range(5000))
    ).encode()
    app_5k = client.post(
        "/api/data-engineering/forms/apply",
        headers=auth_headers(admin),
        files={"file": ("batch5k.tsv", tsv_5k, "text/tab-separated-values")},
    )
    assert app_5k.status_code == 200
    assert app_5k.json()["total_rows"] == 5000
    assert app_5k.json()["new_staff_created"] == 5000

    tsv_5001 = (tsv_5k.decode() + "\nu5001@staffline.local\tUser 5001\tEmergency\tRN\n").encode()
    over_5k = client.post(
        "/api/data-engineering/forms/preview",
        headers=auth_headers(admin),
        files={"file": ("batch5001.tsv", tsv_5001, "text/tab-separated-values")},
    )
    assert over_5k.status_code == 400
    assert "5000" in over_5k.json()["detail"]
