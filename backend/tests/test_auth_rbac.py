from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import auth_headers


def test_staff_ownership_and_cross_user_denial(client: TestClient, actors, catalogue):
    ed1 = actors["staff_ed1"]
    ed2 = actors["staff_ed2"]
    today = date.today()

    # ED1 submits a credential
    res = client.post(
        "/api/credentials",
        headers=auth_headers(ed1),
        json={
            "credential_type_id": catalogue["rn"].id,
            "issue_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=180)).isoformat(),
        },
    )
    assert res.status_code == 201
    cred_id = res.json()["id"]

    # ED1 can view own profile & readiness
    assert client.get(f"/api/staff/{ed1.id}", headers=auth_headers(ed1)).status_code == 200
    assert (
        client.get(f"/api/staff/{ed1.id}/readiness", headers=auth_headers(ed1)).status_code == 200
    )

    # ED2 cannot view ED1 profile, readiness, or upload/resubmit ED1's credential
    assert client.get(f"/api/staff/{ed1.id}", headers=auth_headers(ed2)).status_code == 403
    assert (
        client.get(f"/api/staff/{ed1.id}/readiness", headers=auth_headers(ed2)).status_code == 403
    )
    assert (
        client.get(f"/api/credentials?staff_id={ed1.id}", headers=auth_headers(ed2)).status_code
        == 403
    )
    upload_res = client.post(
        f"/api/credentials/{cred_id}/document",
        headers=auth_headers(ed2),
        files={"file": ("doc.txt", b"evidence", "text/plain")},
    )
    assert upload_res.status_code == 403

    # Staff cannot verify or start review on any credential
    assert (
        client.post(
            f"/api/credentials/{cred_id}/transition",
            headers=auth_headers(ed1),
            json={"target_status": "UNDER_REVIEW"},
        ).status_code
        == 403
    )


def test_manager_department_restrictions_and_self_review_block(
    client: TestClient, actors, catalogue
):
    mgr_ed = actors["mgr_ed"]
    mgr_icu = actors["mgr_icu"]
    ed1 = actors["staff_ed1"]
    icu1 = actors["staff_icu1"]
    today = date.today()

    # ED1 submits credential + uploads evidence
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
        files={"file": ("rn.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
    )

    # ED Manager sees only Emergency staff in directory
    dir_res = client.get("/api/staff", headers=auth_headers(mgr_ed))
    assert dir_res.status_code == 200
    assert all(row["department"] == "Emergency" for row in dir_res.json())

    # ICU Manager cannot view ED1 profile or transition ED1's credential
    assert client.get(f"/api/staff/{ed1.id}", headers=auth_headers(mgr_icu)).status_code == 403
    assert (
        client.post(
            f"/api/credentials/{cred_id}/transition",
            headers=auth_headers(mgr_icu),
            json={"target_status": "UNDER_REVIEW"},
        ).status_code
        == 403
    )

    # ED Manager can view ICU1? No!
    assert client.get(f"/api/staff/{icu1.id}", headers=auth_headers(mgr_ed)).status_code == 403

    # Manager cannot verify their own credential
    own_sub = client.post(
        "/api/credentials",
        headers=auth_headers(mgr_ed),
        json={
            "credential_type_id": catalogue["hipaa"].id,
            "issue_date": today.isoformat(),
            "expiry_date": (today + timedelta(days=365)).isoformat(),
        },
    )
    assert own_sub.status_code == 201
    own_id = own_sub.json()["id"]
    self_review = client.post(
        f"/api/credentials/{own_id}/transition",
        headers=auth_headers(mgr_ed),
        json={"target_status": "UNDER_REVIEW"},
    )
    assert self_review.status_code == 403


def test_admin_only_configuration(client: TestClient, actors):
    admin = actors["admin"]
    mgr_ed = actors["mgr_ed"]
    ed1 = actors["staff_ed1"]

    payload = {
        "code": "PALS_CERT",
        "name": "Pediatric Advanced Life Support",
        "category": "Clinical Certification",
        "description": "Required for pediatric emergency care.",
        "requires_verification": True,
        "is_required_for_readiness": False,
        "validity_period_days": 730,
        "requires_expiry_date": True,
    }

    assert client.post("/api/catalogue", headers=auth_headers(ed1), json=payload).status_code == 403
    assert (
        client.post("/api/catalogue", headers=auth_headers(mgr_ed), json=payload).status_code == 403
    )

    created = client.post("/api/catalogue", headers=auth_headers(admin), json=payload)
    assert created.status_code == 201
    type_id = created.json()["id"]

    # Non-admin cannot patch catalogue
    assert (
        client.patch(
            f"/api/catalogue/{type_id}",
            headers=auth_headers(mgr_ed),
            json={"is_active": False},
        ).status_code
        == 403
    )

    # Admin can deactivate
    patched = client.patch(
        f"/api/catalogue/{type_id}",
        headers=auth_headers(admin),
        json={"is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False
