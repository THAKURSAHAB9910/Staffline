import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import CredentialType, EmploymentStatus, StaffProfile, StaffRole
from app.security import create_access_token, hash_password


@pytest.fixture()
def test_db_and_uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    external_db_url = os.environ.get("TEST_DATABASE_URL")
    if external_db_url:
        db_url = external_db_url
        engine = create_engine(db_url, pool_pre_ping=True)
    else:
        db_file = tmp_path / "test_staffline.db"
        db_url = f"sqlite:///{db_file}"
        engine = create_engine(db_url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _pragma(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-pytest-32-chars-minimum")
    get_settings.cache_clear()

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    yield engine, TestingSession, db_url, upload_dir

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture()
def db(test_db_and_uploads) -> Generator[Session, None, None]:
    _, TestingSession, _, _ = test_db_and_uploads
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_db_and_uploads) -> Generator[TestClient, None, None]:
    _, TestingSession, _, _ = test_db_and_uploads

    def _override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def actors(db: Session) -> dict[str, StaffProfile]:
    pw = hash_password("TestPassword123!")
    admin = StaffProfile(
        staff_code="STF-ADM",
        full_name="Test Admin",
        work_email="admin@test.local",
        department="Operations",
        job_role="Administrator",
        employment_status=EmploymentStatus.ACTIVE,
        role=StaffRole.ADMIN,
        password_hash=pw,
    )
    mgr_ed = StaffProfile(
        staff_code="STF-MGR-ED",
        full_name="ED Manager",
        work_email="mgr.ed@test.local",
        department="Emergency",
        job_role="Department Manager",
        employment_status=EmploymentStatus.ACTIVE,
        role=StaffRole.MANAGER,
        password_hash=pw,
    )
    mgr_icu = StaffProfile(
        staff_code="STF-MGR-ICU",
        full_name="ICU Manager",
        work_email="mgr.icu@test.local",
        department="ICU",
        job_role="Department Manager",
        employment_status=EmploymentStatus.ACTIVE,
        role=StaffRole.MANAGER,
        password_hash=pw,
    )
    staff_ed1 = StaffProfile(
        staff_code="STF-ED1",
        full_name="ED Nurse One",
        work_email="nurse.ed1@test.local",
        department="Emergency",
        job_role="Registered Nurse",
        employment_status=EmploymentStatus.ACTIVE,
        role=StaffRole.STAFF,
        password_hash=pw,
    )
    staff_ed2 = StaffProfile(
        staff_code="STF-ED2",
        full_name="ED Nurse Two",
        work_email="nurse.ed2@test.local",
        department="Emergency",
        job_role="Registered Nurse",
        employment_status=EmploymentStatus.ACTIVE,
        role=StaffRole.STAFF,
        password_hash=pw,
    )
    staff_icu1 = StaffProfile(
        staff_code="STF-ICU1",
        full_name="ICU Tech One",
        work_email="tech.icu1@test.local",
        department="ICU",
        job_role="Critical Care Tech",
        employment_status=EmploymentStatus.ACTIVE,
        role=StaffRole.STAFF,
        password_hash=pw,
    )
    db.add_all([admin, mgr_ed, mgr_icu, staff_ed1, staff_ed2, staff_icu1])
    db.commit()
    return {
        "admin": admin,
        "mgr_ed": mgr_ed,
        "mgr_icu": mgr_icu,
        "staff_ed1": staff_ed1,
        "staff_ed2": staff_ed2,
        "staff_icu1": staff_icu1,
    }


@pytest.fixture()
def catalogue(db: Session) -> dict[str, CredentialType]:
    rn = CredentialType(
        code="RN_LICENSE",
        name="State Nursing License",
        category="Licensure",
        description="Active nursing license.",
        requires_verification=True,
        is_required_for_readiness=True,
        validity_period_days=365,
        requires_expiry_date=True,
        is_active=True,
    )
    hipaa = CredentialType(
        code="HIPAA_TRAINING",
        name="Privacy Training",
        category="Compliance",
        description="Annual privacy attestation.",
        requires_verification=False,
        is_required_for_readiness=True,
        validity_period_days=365,
        requires_expiry_date=True,
        is_active=True,
    )
    db.add_all([rn, hipaa])
    db.commit()
    return {"rn": rn, "hipaa": hipaa}


def auth_headers(staff: StaffProfile) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(staff)}"}
