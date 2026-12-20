from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

from app.models import EmploymentStatus, LeaveType
from tests.conftest import auth_headers


def test_scheduling_validation_overnight_overlaps_and_rbac(client: TestClient, db, actors):
    mgr_ed = actors["mgr_ed"]
    mgr_icu = actors["mgr_icu"]
    ed1 = actors["staff_ed1"]
    icu1 = actors["staff_icu1"]

    # Staff cannot create shifts
    day = date.today() + timedelta(days=5)
    start = datetime(day.year, day.month, day.day, 22, 0, tzinfo=UTC)
    end_overnight = start + timedelta(hours=10)

    assert (
        client.post(
            "/api/schedules/shifts",
            headers=auth_headers(ed1),
            json={
                "staff_id": ed1.id,
                "department": "Emergency",
                "role_title": "RN",
                "start_at": start.isoformat(),
                "end_at": end_overnight.isoformat(),
            },
        ).status_code
        == 403
    )

    # ICU manager cannot schedule ED staff
    assert (
        client.post(
            "/api/schedules/shifts",
            headers=auth_headers(mgr_icu),
            json={
                "staff_id": ed1.id,
                "department": "Emergency",
                "role_title": "RN",
                "start_at": start.isoformat(),
                "end_at": end_overnight.isoformat(),
            },
        ).status_code
        == 403
    )

    # ED manager creates overnight shift
    created = client.post(
        "/api/schedules/shifts",
        headers=auth_headers(mgr_ed),
        json={
            "staff_id": ed1.id,
            "department": "Emergency",
            "role_title": "Registered Nurse",
            "start_at": start.isoformat(),
            "end_at": end_overnight.isoformat(),
            "break_minutes": 30,
        },
    )
    assert created.status_code == 201
    assert created.json()["scheduled_minutes"] == 570
    assert created.json()["credential_readiness"] == "ACTION_REQUIRED"

    # Overlapping shift rejected with 409
    overlap = client.post(
        "/api/schedules/shifts",
        headers=auth_headers(mgr_ed),
        json={
            "staff_id": ed1.id,
            "department": "Emergency",
            "role_title": "Registered Nurse",
            "start_at": (start + timedelta(hours=2)).isoformat(),
            "end_at": (end_overnight + timedelta(hours=1)).isoformat(),
        },
    )
    assert overlap.status_code == 409

    # Terminated staff cannot be scheduled
    icu1.employment_status = EmploymentStatus.TERMINATED
    db.commit()
    term_res = client.post(
        "/api/schedules/shifts",
        headers=auth_headers(mgr_icu),
        json={
            "staff_id": icu1.id,
            "department": "ICU",
            "role_title": "Tech",
            "start_at": start.isoformat(),
            "end_at": end_overnight.isoformat(),
        },
    )
    assert term_res.status_code == 409


def test_shift_change_lifecycle_and_concurrency_guards(client: TestClient, actors):
    mgr_ed = actors["mgr_ed"]
    mgr_icu = actors["mgr_icu"]
    ed1 = actors["staff_ed1"]
    ed2 = actors["staff_ed2"]

    day = date.today() + timedelta(days=4)
    start = datetime(day.year, day.month, day.day, 8, 0, tzinfo=UTC)
    end = start + timedelta(hours=8)

    shift = client.post(
        "/api/schedules/shifts",
        headers=auth_headers(mgr_ed),
        json={
            "staff_id": ed1.id,
            "department": "Emergency",
            "role_title": "RN",
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
        },
    ).json()

    # ED1 requests change with ED2 replacement
    sc = client.post(
        "/api/schedules/shift-changes",
        headers=auth_headers(ed1),
        json={
            "shift_id": shift["id"],
            "proposed_replacement_id": ed2.id,
            "reason": "Medical appointment conflict.",
        },
    )
    assert sc.status_code == 201
    sc_id = sc.json()["id"]

    # Pending request does NOT alter schedule
    assert (
        client.get(f"/api/schedules/shifts/{shift['id']}", headers=auth_headers(ed1)).json()[
            "staff_id"
        ]
        == ed1.id
    )

    # Duplicate pending request blocked (409)
    dup = client.post(
        "/api/schedules/shift-changes",
        headers=auth_headers(ed1),
        json={"shift_id": shift["id"], "proposed_replacement_id": ed2.id, "reason": "Duplicate"},
    )
    assert dup.status_code == 409

    # Cross-department manager cannot approve
    assert (
        client.post(
            f"/api/schedules/shift-changes/{sc_id}/decision",
            headers=auth_headers(mgr_icu),
            json={"decision": "APPROVED"},
        ).status_code
        == 403
    )

    # ED manager approves -> authoritative shift reassigned to ED2 & both notified
    dec = client.post(
        f"/api/schedules/shift-changes/{sc_id}/decision",
        headers=auth_headers(mgr_ed),
        json={"decision": "APPROVED"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "APPROVED"

    updated_shift = client.get(
        f"/api/schedules/shifts/{shift['id']}", headers=auth_headers(ed2)
    ).json()
    assert updated_shift["staff_id"] == ed2.id

    # Re-deciding already approved request fails (409)
    assert (
        client.post(
            f"/api/schedules/shift-changes/{sc_id}/decision",
            headers=auth_headers(mgr_ed),
            json={"decision": "REJECTED", "review_reason": "Too late"},
        ).status_code
        == 409
    )


def test_leave_entitlements_overlaps_documents_and_approvals(client: TestClient, db, actors):
    admin = actors["admin"]
    mgr_ed = actors["mgr_ed"]
    ed1 = actors["staff_ed1"]
    ed2 = actors["staff_ed2"]

    lt = LeaveType(
        code="ANNUAL",
        name="Annual Leave",
        description="Annual paid leave.",
        requires_document=False,
        is_active=True,
    )
    db.add(lt)
    db.commit()

    # Unconfigured entitlement reports configured=False (never invented)
    b0 = client.get(f"/api/leave/balances/{ed1.id}?year=2026", headers=auth_headers(ed1)).json()
    assert b0[0]["configured"] is False
    assert b0[0]["total_days"] is None

    # Admin configures entitlement
    client.post(
        "/api/leave/entitlements",
        headers=auth_headers(admin),
        json={"staff_id": ed1.id, "leave_type_id": lt.id, "year": 2026, "total_days": 12},
    )

    s_date = date(2026, 12, 24)
    e_date = date(2026, 12, 26)
    lv = client.post(
        "/api/leave/requests",
        headers=auth_headers(ed1),
        json={
            "leave_type_id": lt.id,
            "start_date": s_date.isoformat(),
            "end_date": e_date.isoformat(),
            "reason": "Family travel.",
        },
    )
    assert lv.status_code == 201
    lv_id = lv.json()["id"]

    # Attach private document; ED2 cannot download it (403)
    up = client.post(
        f"/api/leave/requests/{lv_id}/document",
        headers=auth_headers(ed1),
        files={"file": ("note.txt", b"leave note", "text/plain")},
    )
    assert up.status_code == 200
    assert (
        client.get(f"/api/leave/requests/{lv_id}/document", headers=auth_headers(ed2)).status_code
        == 403
    )

    # Overlapping leave request rejected (409)
    assert (
        client.post(
            "/api/leave/requests",
            headers=auth_headers(ed1),
            json={
                "leave_type_id": lt.id,
                "start_date": date(2026, 12, 25).isoformat(),
                "end_date": date(2026, 12, 27).isoformat(),
                "reason": "Overlap test",
            },
        ).status_code
        == 409
    )

    # Manager approves -> remaining_days decremented by 3
    app_res = client.post(
        f"/api/leave/requests/{lv_id}/decision",
        headers=auth_headers(mgr_ed),
        json={"decision": "APPROVED"},
    )
    assert app_res.status_code == 200
    b1 = client.get(f"/api/leave/balances/{ed1.id}?year=2026", headers=auth_headers(ed1)).json()
    assert b1[0]["used_days"] == 3
    assert b1[0]["remaining_days"] == 9


def test_timesheet_lifecycle_validation_and_dashboards(client: TestClient, actors):
    mgr_ed = actors["mgr_ed"]
    ed1 = actors["staff_ed1"]
    ed2 = actors["staff_ed2"]

    day = date.today() - timedelta(days=1)
    start = datetime(day.year, day.month, day.day, 7, 0, tzinfo=UTC)
    end = start + timedelta(hours=8, minutes=30)

    shift = client.post(
        "/api/schedules/shifts",
        headers=auth_headers(mgr_ed),
        json={
            "staff_id": ed1.id,
            "department": "Emergency",
            "role_title": "RN",
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "break_minutes": 30,
        },
    ).json()

    # ED2 cannot submit timesheet for ED1's shift
    assert (
        client.post(
            "/api/timesheets",
            headers=auth_headers(ed2),
            json={
                "shift_id": shift["id"],
                "actual_start_at": start.isoformat(),
                "actual_end_at": end.isoformat(),
                "break_minutes": 30,
            },
        ).status_code
        == 403
    )

    # Invalid break >= duration blocked (422)
    assert (
        client.post(
            "/api/timesheets",
            headers=auth_headers(ed1),
            json={
                "shift_id": shift["id"],
                "actual_start_at": start.isoformat(),
                "actual_end_at": (start + timedelta(hours=1)).isoformat(),
                "break_minutes": 60,
            },
        ).status_code
        == 422
    )

    # Submit valid timesheet
    ts = client.post(
        "/api/timesheets",
        headers=auth_headers(ed1),
        json={
            "shift_id": shift["id"],
            "actual_start_at": start.isoformat(),
            "actual_end_at": (end + timedelta(minutes=15)).isoformat(),
            "break_minutes": 30,
        },
    )
    assert ts.status_code == 201
    ts_id = ts.json()["id"]
    assert ts.json()["variance_minutes"] == 15

    # Duplicate submission for same shift blocked (409)
    assert (
        client.post(
            "/api/timesheets",
            headers=auth_headers(ed1),
            json={
                "shift_id": shift["id"],
                "actual_start_at": start.isoformat(),
                "actual_end_at": end.isoformat(),
                "break_minutes": 30,
            },
        ).status_code
        == 409
    )

    # Reject -> Resubmit -> Approve -> Cannot resubmit after approval
    rej = client.post(
        f"/api/timesheets/{ts_id}/decision",
        headers=auth_headers(mgr_ed),
        json={"decision": "REJECTED", "review_reason": "Please confirm 15m overtime."},
    )
    assert rej.status_code == 200

    resub = client.post(
        f"/api/timesheets/{ts_id}/resubmit",
        headers=auth_headers(ed1),
        json={
            "actual_start_at": start.isoformat(),
            "actual_end_at": end.isoformat(),
            "break_minutes": 30,
            "notes": "Corrected to scheduled end.",
        },
    )
    assert resub.status_code == 200
    assert resub.json()["revision_count"] == 2

    app = client.post(
        f"/api/timesheets/{ts_id}/decision",
        headers=auth_headers(mgr_ed),
        json={"decision": "APPROVED"},
    )
    assert app.status_code == 200

    # Cannot edit/resubmit after approval
    assert (
        client.post(
            f"/api/timesheets/{ts_id}/resubmit",
            headers=auth_headers(ed1),
            json={
                "actual_start_at": start.isoformat(),
                "actual_end_at": end.isoformat(),
                "break_minutes": 30,
            },
        ).status_code
        == 409
    )

    # Dashboards & Notifications
    assert client.get("/api/dashboard/manager", headers=auth_headers(ed1)).status_code == 403
    mgr_dash = client.get("/api/dashboard/manager", headers=auth_headers(mgr_ed))
    assert mgr_dash.status_code == 200
    assert mgr_dash.json()["historical_approved_timesheets_count"] == 1

    notes = client.get("/api/notifications", headers=auth_headers(ed1)).json()
    assert len(notes) >= 2
    assert (
        client.post(
            f"/api/notifications/{notes[0]['id']}/read", headers=auth_headers(ed2)
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/notifications/{notes[0]['id']}/read", headers=auth_headers(ed1)
        ).status_code
        == 200
    )
