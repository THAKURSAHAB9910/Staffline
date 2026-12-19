from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import CredentialStatus, StaffCredential
from app.services.lifecycle import effective_credential_status
from app.services.readiness import compute_staff_readiness
from tests.conftest import auth_headers


def test_invalid_credential_state_transitions_and_missing_evidence(
    client: TestClient, actors, catalogue
):
    ed1 = actors["staff_ed1"]
    mgr_ed = actors["mgr_ed"]
    today = date.today()

    sub = client.post(
        "/api/credentials",
        headers=auth_headers(ed1),
        json={
            "credential_type_id": catalogue["rn"].id,
            "issue_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=365)).isoformat(),
        },
    )
    assert sub.status_code == 201
    cred_id = sub.json()["id"]
    assert sub.json()["verification_status"] == "PENDING"

    # Cannot jump directly from PENDING to VERIFIED
    direct_verify = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "VERIFIED"},
    )
    assert direct_verify.status_code == 409

    # Move PENDING -> UNDER_REVIEW
    to_review = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "UNDER_REVIEW"},
    )
    assert to_review.status_code == 200

    # Cannot verify a credential requiring verification without source evidence
    no_doc_verify = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "VERIFIED"},
    )
    assert no_doc_verify.status_code == 422

    # Reject without reason fails validation (422)
    no_reason_reject = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "REJECTED", "rejection_reason": "   "},
    )
    assert no_reason_reject.status_code == 422

    # Reject with reason succeeds
    rejected = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "REJECTED", "rejection_reason": "Missing license document."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["verification_status"] == "REJECTED"

    # Cannot jump REJECTED -> VERIFIED directly
    invalid_after_reject = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "VERIFIED"},
    )
    assert invalid_after_reject.status_code == 409

    # Staff uploads document and resubmits -> PENDING
    up = client.post(
        f"/api/credentials/{cred_id}/document",
        headers=auth_headers(ed1),
        files={"file": ("license.pdf", b"%PDF-1.4 valid", "application/pdf")},
    )
    assert up.status_code == 200

    resub = client.post(
        f"/api/credentials/{cred_id}/resubmit",
        headers=auth_headers(ed1),
        json={
            "issue_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=365)).isoformat(),
        },
    )
    assert resub.status_code == 200
    assert resub.json()["verification_status"] == "PENDING"
    assert resub.json()["rejection_reason"] is None


def test_expiry_calculation_and_boundary_dates(db: Session, actors, catalogue):
    ed1 = actors["staff_ed1"]
    mgr_ed = actors["mgr_ed"]
    boundary_date = date(2026, 6, 15)

    cred = StaffCredential(
        staff_id=ed1.id,
        credential_type_id=catalogue["rn"].id,
        issue_date=date(2025, 6, 15),
        expiry_date=boundary_date,
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.VERIFIED,
        verified_by_id=mgr_ed.id,
        source_document_storage_key="synthetic.pdf",
    )
    db.add(cred)
    db.commit()

    # On the exact expiry date, credential is still valid
    assert effective_credential_status(cred, as_of_date=boundary_date) == CredentialStatus.VERIFIED
    # One day after expiry date, credential is EXPIRED
    assert (
        effective_credential_status(cred, as_of_date=boundary_date + timedelta(days=1))
        == CredentialStatus.EXPIRED
    )


def test_readiness_never_reports_ready_with_missing_or_expired(db: Session, actors, catalogue):
    ed1 = actors["staff_ed1"]
    mgr_ed = actors["mgr_ed"]
    today = date(2026, 6, 15)

    # No submissions at all -> ACTION_REQUIRED, missing_count == 2
    r0 = compute_staff_readiness(db, ed1, as_of_date=today)
    assert r0.overall_status == "ACTION_REQUIRED"
    assert r0.missing_count == 2
    assert r0.verified_required_count == 0
    assert len(r0.attention_items) == 2

    # Add verified RN license with missing source document -> NOT READY
    rn_cred = StaffCredential(
        staff_id=ed1.id,
        credential_type_id=catalogue["rn"].id,
        issue_date=date(2025, 6, 15),
        expiry_date=date(2027, 6, 15),
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.VERIFIED,
        verified_by_id=mgr_ed.id,
        source_document_storage_key=None,
    )
    hipaa_cred = StaffCredential(
        staff_id=ed1.id,
        credential_type_id=catalogue["hipaa"].id,
        issue_date=date(2026, 1, 1),
        expiry_date=date(2028, 1, 1),
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.VERIFIED,
        verified_by_id=mgr_ed.id,
    )
    db.add_all([rn_cred, hipaa_cred])
    db.commit()

    r1 = compute_staff_readiness(db, ed1, as_of_date=today)
    assert r1.overall_status == "ACTION_REQUIRED"
    assert any(item.credential_type_code == "RN_LICENSE" for item in r1.attention_items)

    # Attach document -> now READY
    rn_cred.source_document_storage_key = "doc.pdf"
    db.commit()
    r2 = compute_staff_readiness(db, ed1, as_of_date=today)
    assert r2.overall_status == "READY"
    assert r2.verified_required_count == 2
    assert len(r2.attention_items) == 0

    # Advance date past RN expiry -> ACTION_REQUIRED, expired_count == 1
    r3 = compute_staff_readiness(db, ed1, as_of_date=date(2027, 6, 16))
    assert r3.overall_status == "ACTION_REQUIRED"
    assert r3.expired_count == 1
    assert r3.attention_items[0].state == "EXPIRED"


def test_duplicate_submissions_rejected(client: TestClient, actors, catalogue):
    ed1 = actors["staff_ed1"]
    today = date.today()
    payload = {
        "credential_type_id": catalogue["rn"].id,
        "issue_date": today.isoformat(),
        "expiry_date": (today + timedelta(days=365)).isoformat(),
    }

    first = client.post("/api/credentials", headers=auth_headers(ed1), json=payload)
    assert first.status_code == 201

    duplicate = client.post("/api/credentials", headers=auth_headers(ed1), json=payload)
    assert duplicate.status_code == 409
