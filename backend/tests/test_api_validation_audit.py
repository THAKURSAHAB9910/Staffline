from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import auth_headers


def test_audit_records_created_and_restricted(client: TestClient, actors, catalogue):
    admin = actors["admin"]
    ed1 = actors["staff_ed1"]
    mgr_ed = actors["mgr_ed"]
    today = date.today()

    # Staff submits + uploads + Manager reviews & verifies
    sub = client.post(
        "/api/credentials",
        headers=auth_headers(ed1),
        json={
            "credential_type_id": catalogue["rn"].id,
            "issue_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=365)).isoformat(),
        },
    )
    cred_id = sub.json()["id"]

    client.post(
        f"/api/credentials/{cred_id}/document",
        headers=auth_headers(ed1),
        files={"file": ("rn_cert.txt", b"synthetic certificate", "text/plain")},
    )
    client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "UNDER_REVIEW"},
    )
    client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "VERIFIED"},
    )

    # Ordinary staff cannot access audit trail
    assert client.get("/api/audit", headers=auth_headers(ed1)).status_code == 403

    # Audit log cannot be modified or deleted (no PUT/PATCH/DELETE)
    assert client.delete("/api/audit", headers=auth_headers(admin)).status_code == 405

    # Admin sees all recorded actions
    audit_res = client.get("/api/audit", headers=auth_headers(admin))
    assert audit_res.status_code == 200
    actions = [row["action"] for row in audit_res.json()]
    assert "CREDENTIAL_SUBMITTED" in actions
    assert "CREDENTIAL_DOCUMENT_UPLOADED" in actions
    assert "CREDENTIAL_REVIEW_STARTED" in actions
    assert "CREDENTIAL_VERIFIED" in actions


def test_api_validation_and_error_handling(client: TestClient, actors, catalogue):
    ed1 = actors["staff_ed1"]

    # Unauthenticated access rejected
    assert client.get("/api/staff").status_code == 401

    # Invalid login
    assert (
        client.post(
            "/api/auth/login",
            json={"work_email": "nurse.ed1@test.local", "password": "wrong-password"},
        ).status_code
        == 401
    )

    # Expiry before issue date rejected by Pydantic
    bad_dates = client.post(
        "/api/credentials",
        headers=auth_headers(ed1),
        json={
            "credential_type_id": catalogue["rn"].id,
            "issue_date": "2026-06-10",
            "expiry_date": "2026-06-01",
        },
    )
    assert bad_dates.status_code == 422

    # Valid submission then invalid file type upload
    good = client.post(
        "/api/credentials",
        headers=auth_headers(ed1),
        json={
            "credential_type_id": catalogue["rn"].id,
            "issue_date": "2026-06-01",
        },
    )
    assert good.status_code == 201
    cred_id = good.json()["id"]

    bad_file = client.post(
        f"/api/credentials/{cred_id}/document",
        headers=auth_headers(ed1),
        files={"file": ("malware.exe", b"MZ", "application/x-msdownload")},
    )
    assert bad_file.status_code == 400

    empty_file = client.post(
        f"/api/credentials/{cred_id}/document",
        headers=auth_headers(ed1),
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty_file.status_code == 400
