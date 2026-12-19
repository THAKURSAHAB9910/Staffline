import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import AuditLog, StaffCredential
from tests.conftest import auth_headers

IS_POSTGRES = os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql")


@pytest.mark.skipif(not IS_POSTGRES, reason="Requires PostgreSQL TEST_DATABASE_URL")
def test_postgres_concurrent_duplicate_submissions_prevented(client: TestClient, actors, catalogue):
    ed1 = actors["staff_ed1"]
    today = date.today()
    payload = {
        "credential_type_id": catalogue["rn"].id,
        "issue_date": today.isoformat(),
        "expiry_date": (today + timedelta(days=365)).isoformat(),
    }

    def _submit():
        return client.post("/api/credentials", headers=auth_headers(ed1), json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(list(pool.map(lambda _: _submit(), range(2))))

    assert statuses == [201, 409]


@pytest.mark.skipif(not IS_POSTGRES, reason="Requires PostgreSQL TEST_DATABASE_URL")
def test_postgres_concurrent_manager_reviews_serialized(client: TestClient, db, actors, catalogue):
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

    up = client.post(
        f"/api/credentials/{cred_id}/document",
        headers=auth_headers(ed1),
        files={"file": ("rn.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
    )
    assert up.status_code == 200

    rev = client.post(
        f"/api/credentials/{cred_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "UNDER_REVIEW"},
    )
    assert rev.status_code == 200

    def _decide(target_status: str) -> int:
        body = {"target_status": target_status}
        if target_status == "REJECTED":
            body["rejection_reason"] = "Concurrent rejection reason for test."
        return client.post(
            f"/api/credentials/{cred_id}/transition",
            headers=auth_headers(mgr_ed),
            json=body,
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(list(pool.map(_decide, ["VERIFIED", "REJECTED"])))

    assert results == [200, 409]

    db.expire_all()
    cred = db.get(StaffCredential, cred_id)
    assert cred is not None
    assert cred.verification_status.value in {"VERIFIED", "REJECTED"}

    decision_logs = db.scalars(
        select(AuditLog).where(
            AuditLog.entity_type == "staff_credential",
            AuditLog.entity_id == str(cred_id),
            AuditLog.action.in_(["CREDENTIAL_VERIFIED", "CREDENTIAL_REJECTED"]),
        )
    ).all()
    assert len(decision_logs) == 1
