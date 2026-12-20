from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import (
    CredentialStatus,
    CredentialType,
    LeaveRequest,
    LeaveType,
    RequestDecisionStatus,
    Shift,
    ShiftStatus,
    StaffCredential,
)
from app.routers.auth import clear_login_rate_limits
from app.services.agent_orchestrator import execute_registered_tool
from tests.conftest import auth_headers


def test_security_headers_login_rate_limit_and_analytics_csv_export(client: TestClient, db, actors):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.headers.get("x-content-type-options") == "nosniff"
    assert health.headers.get("x-frame-options") == "DENY"
    assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    # Shared DB-backed rate-limit check across separate TestClient sessions
    from app.main import app as fastapi_app

    clear_login_rate_limits(db)
    try:
        for _ in range(15):
            r = client.post(
                "/api/auth/login",
                json={"work_email": "ratelimit@test.local", "password": "WrongPassword123!"},
            )
            assert r.status_code == 401
        second_worker_client = TestClient(fastapi_app)
        blocked = second_worker_client.post(
            "/api/auth/login",
            json={"work_email": "ratelimit@test.local", "password": "WrongPassword123!"},
        )
        assert blocked.status_code == 429
    finally:
        clear_login_rate_limits(db)

    # Analytics CSV export RBAC
    staff_ed1 = actors["staff_ed1"]
    mgr_ed = actors["mgr_ed"]
    assert client.get("/api/analytics/export", headers=auth_headers(staff_ed1)).status_code == 403
    assert (
        client.get(
            "/api/analytics/export",
            headers=auth_headers(mgr_ed),
            params={"department": "ICU"},
        ).status_code
        == 403
    )
    csv_ok = client.get("/api/analytics/export", headers=auth_headers(mgr_ed))
    assert csv_ok.status_code == 200
    assert "text/csv" in csv_ok.headers["content-type"]
    assert "snapshot_date,department" in csv_ok.text


def test_workforce_risk_radar_readiness_score_and_what_if_simulator(client: TestClient, db, actors):
    staff_ed1 = actors["staff_ed1"]
    staff_ed2 = actors["staff_ed2"]
    staff_icu = actors["staff_icu1"]
    mgr_ed = actors["mgr_ed"]

    today = date.today()
    now = datetime.now(UTC)

    # Required credential: verified for staff_ed2, expiring in 3 days for staff_ed1
    ct = CredentialType(
        code="RADAR_RN",
        name="Radar RN License",
        category="Clinical",
        description="Required RN License",
        requires_verification=True,
        is_required_for_readiness=True,
        validity_period_days=365,
        requires_expiry_date=True,
        is_active=True,
    )
    lt = LeaveType(code="RADAR_AL", name="Annual Leave", description="Annual leave", is_active=True)
    db.add_all([ct, lt])
    db.flush()

    db.add_all(
        [
            StaffCredential(
                staff_id=staff_ed1.id,
                credential_type_id=ct.id,
                issue_date=today - timedelta(days=360),
                expiry_date=today + timedelta(days=3),
                verification_status=CredentialStatus.VERIFIED,
            ),
            StaffCredential(
                staff_id=staff_ed2.id,
                credential_type_id=ct.id,
                issue_date=today - timedelta(days=30),
                expiry_date=today + timedelta(days=335),
                verification_status=CredentialStatus.VERIFIED,
                source_document_storage_key="test/rad_ed2.pdf",
            ),
        ]
    )

    # Shift for staff_ed1 in 5 days (after credential expires) + approved leave overlap
    sh = Shift(
        staff_id=staff_ed1.id,
        department="Emergency",
        role_title=staff_ed1.job_role,
        shift_date=today + timedelta(days=5),
        start_at=now + timedelta(days=5),
        end_at=now + timedelta(days=5, hours=8),
        break_minutes=30,
        status=ShiftStatus.SCHEDULED,
    )
    lv = LeaveRequest(
        staff_id=staff_ed1.id,
        leave_type_id=lt.id,
        start_date=today + timedelta(days=5),
        end_date=today + timedelta(days=5),
        reason="Approved leave conflict test",
        status=RequestDecisionStatus.APPROVED,
    )
    db.add_all([sh, lv])
    db.commit()

    # RBAC checks
    assert (
        client.get("/api/risk-radar/findings", headers=auth_headers(staff_ed1)).status_code == 403
    )
    assert (
        client.get(
            "/api/risk-radar/findings",
            headers=auth_headers(mgr_ed),
            params={"department": "ICU"},
        ).status_code
        == 403
    )

    findings_resp = client.get("/api/risk-radar/findings", headers=auth_headers(mgr_ed))
    assert findings_resp.status_code == 200
    f_body = findings_resp.json()
    categories = {f["category"] for f in f_body["findings"]}
    assert "SCHEDULED_DURING_APPROVED_LEAVE" in categories
    assert "CREDENTIAL_EXPIRING_SOON" in categories
    assert f_body["confirmed_conflicts_count"] >= 1

    score_resp = client.get("/api/risk-radar/readiness-score", headers=auth_headers(mgr_ed))
    assert score_resp.status_code == 200
    s_body = score_resp.json()
    assert 0.0 <= s_body["score"] <= 100.0
    assert "does not imply legal or regulatory certification" in s_body["methodology"].lower()

    # What-If Simulation: read-only, identifies feasible replacement staff_ed2, rejects cross-dept
    cross_sim = client.post(
        "/api/risk-radar/simulate",
        headers=auth_headers(mgr_ed),
        json={"scenario_type": "STAFF_UNAVAILABLE", "staff_ids": [staff_icu.id]},
    )
    assert cross_sim.status_code == 403

    before_shift_count = db.scalar(select(func.count(Shift.id)))
    sim_resp = client.post(
        "/api/risk-radar/simulate",
        headers=auth_headers(mgr_ed),
        json={"scenario_type": "STAFF_UNAVAILABLE", "staff_ids": [staff_ed1.id]},
    )
    assert sim_resp.status_code == 200
    sim = sim_resp.json()
    assert sim["mutated_production_data"] is False
    assert sim["after_summary"]["impacted_shifts_count"] == 1
    assert any(a["candidate_staff_id"] == staff_ed2.id for a in sim["feasible_alternatives"])
    assert db.scalar(select(func.count(Shift.id))) == before_shift_count


def test_workforce_copilot_new_tools_and_authorization(client: TestClient, db, actors):
    staff_ed1 = actors["staff_ed1"]
    mgr_ed = actors["mgr_ed"]

    tools_resp = client.get("/api/assistant/tools", headers=auth_headers(staff_ed1))
    assert tools_resp.status_code == 200
    tool_auth = {t["name"]: t["authorized"] for t in tools_resp.json()}
    assert len(tool_auth) == 10
    assert tool_auth["run_workforce_risk_radar"] is False
    assert tool_auth["run_what_if_simulation"] is False
    assert tool_auth["get_recent_audit_history"] is False

    # Staff cannot invoke Risk Radar or What-If tools directly
    r1, _ = execute_registered_tool(
        db, actor=staff_ed1, tool_name="run_workforce_risk_radar", raw_args={}
    )
    assert r1.status == "DENIED"
    r2, _ = execute_registered_tool(
        db, actor=staff_ed1, tool_name="run_what_if_simulation", raw_args={}
    )
    assert r2.status == "DENIED"

    # Manager Copilot context-aware Risk Radar & What-If queries
    q_risk = client.post(
        "/api/assistant/query",
        headers=auth_headers(mgr_ed),
        json={
            "workflow": "manager_decision_support",
            "query": "What requires my attention today and what are the unresolved risks?",
        },
    )
    assert q_risk.status_code == 200
    assert any(
        t["tool_name"] == "run_workforce_risk_radar" and t["status"] == "OK"
        for t in q_risk.json()["tools_executed"]
    )

    q_sim = client.post(
        "/api/assistant/query",
        headers=auth_headers(mgr_ed),
        json={
            "workflow": "manager_decision_support",
            "query": "What would happen if a staff member became unavailable?",
        },
    )
    assert q_sim.status_code == 200
    assert any(
        t["tool_name"] == "run_what_if_simulation" and t["status"] == "OK"
        for t in q_sim.json()["tools_executed"]
    )


def test_readiness_endpoint_request_id_and_supabase_storage_adapter(
    client: TestClient, db, actors, monkeypatch
):
    from unittest.mock import MagicMock, patch

    import pytest

    from app.config import get_settings
    from app.services.storage import (
        build_private_download_response,
        delete_private_document,
        save_private_document,
    )

    ready = client.get("/ready", headers={"X-Request-ID": "req-audit-123"})
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert ready.json()["database"] == "ok"
    assert ready.headers.get("x-request-id") == "req-audit-123"

    # Missing Supabase credentials fail startup security validation
    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="SUPABASE_URL"):
        get_settings().validate_runtime_security()

    # Valid Supabase config -> upload, download, delete via mocked httpx.Client
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "staffline-private-uploads")
    get_settings.cache_clear()

    import io

    from fastapi import UploadFile

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.return_value = MagicMock(status_code=200, text="{}")
    mock_client.get.return_value = MagicMock(status_code=200, content=b"%PDF-1.4\ntest")
    mock_client.delete.return_value = MagicMock(status_code=200)

    import asyncio

    with patch("app.services.storage.httpx.Client", return_value=mock_client):
        uf = UploadFile(
            filename="evidence.pdf",
            file=io.BytesIO(b"%PDF-1.4\ntest"),
            headers={"content-type": "application/pdf"},
        )
        stored = asyncio.run(save_private_document(uf))
        assert stored.storage_key.endswith(".pdf")
        assert mock_client.post.called

        dl = build_private_download_response(
            stored.storage_key, filename="evidence.pdf", content_type="application/pdf"
        )
        assert dl.body == b"%PDF-1.4\ntest"
        assert dl.headers.get("x-content-type-options") == "nosniff"
        assert dl.headers.get("content-security-policy") == "sandbox"

        delete_private_document(stored.storage_key)
        assert mock_client.delete.called

        # Quota exceeded -> 507 Insufficient Storage (never silent ephemeral fallback)
        mock_client.post.return_value = MagicMock(status_code=507, text="quota exceeded")
        uf2 = UploadFile(
            filename="big.pdf",
            file=io.BytesIO(b"%PDF-1.4\ntest"),
            headers={"content-type": "application/pdf"},
        )
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(save_private_document(uf2))
        assert exc_info.value.status_code == 507

        # Bucket file-size limit -> 413 Payload Too Large (distinct from 507 quota)
        mock_client.post.return_value = MagicMock(
            status_code=413, text="The object exceeded the maximum allowed size"
        )
        with pytest.raises(HTTPException) as exc_413:
            asyncio.run(
                save_private_document(
                    UploadFile(
                        filename="toolarge.pdf",
                        file=io.BytesIO(b"%PDF-1.4\ntest"),
                        headers={"content-type": "application/pdf"},
                    )
                )
            )
        assert exc_413.value.status_code == 413

        # Upstream 500 outage -> 503 Service Unavailable
        mock_client.post.return_value = MagicMock(status_code=500, text="Internal Server Error")
        with pytest.raises(HTTPException) as exc_500:
            asyncio.run(
                save_private_document(
                    UploadFile(
                        filename="outage.pdf",
                        file=io.BytesIO(b"%PDF-1.4\ntest"),
                        headers={"content-type": "application/pdf"},
                    )
                )
            )
        assert exc_500.value.status_code == 503

        # Missing bucket -> 503
        mock_client.post.return_value = MagicMock(status_code=404, text="Bucket not found")
        with pytest.raises(HTTPException) as exc_missing:
            asyncio.run(
                save_private_document(
                    UploadFile(
                        filename="missing.pdf",
                        file=io.BytesIO(b"%PDF-1.4\ntest"),
                        headers={"content-type": "application/pdf"},
                    )
                )
            )
        assert exc_missing.value.status_code == 503

        # Auth/permission failure -> 503 without leaking keys
        mock_client.post.return_value = MagicMock(status_code=403, text="Forbidden")
        with pytest.raises(HTTPException) as exc_auth:
            asyncio.run(
                save_private_document(
                    UploadFile(
                        filename="auth.pdf",
                        file=io.BytesIO(b"%PDF-1.4\ntest"),
                        headers={"content-type": "application/pdf"},
                    )
                )
            )
        assert exc_auth.value.status_code == 503
        assert "test-service-role-key" not in str(exc_auth.value.detail)

        # Timeout -> 504
        import httpx

        mock_client.post.side_effect = httpx.TimeoutException("timeout")
        with pytest.raises(HTTPException) as exc_to:
            asyncio.run(
                save_private_document(
                    UploadFile(
                        filename="timeout.pdf",
                        file=io.BytesIO(b"%PDF-1.4\ntest"),
                        headers={"content-type": "application/pdf"},
                    )
                )
            )
        assert exc_to.value.status_code == 504
        mock_client.post.side_effect = None

        # /ready reports degraded:bucket_missing when bucket check returns 404
        mock_client.get.return_value = MagicMock(status_code=404)
        ready_deg = client.get("/ready")
        assert ready_deg.status_code == 200
        assert ready_deg.json()["status"] == "degraded"
        assert ready_deg.json()["storage"] == "degraded:bucket_missing"

    get_settings.cache_clear()
