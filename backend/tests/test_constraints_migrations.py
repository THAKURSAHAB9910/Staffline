from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.models import CredentialStatus, CredentialType, StaffCredential


def test_alembic_upgrade_and_downgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "alembic_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    get_settings.cache_clear()

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(alembic_cfg, "head")

    from app.database import _make_engine

    engine = _make_engine(f"sqlite:///{db_file}")
    tables = set(inspect(engine).get_table_names())
    assert {"staff_profiles", "credential_types", "staff_credentials", "audit_logs"}.issubset(
        tables
    )
    engine.dispose()

    command.downgrade(alembic_cfg, "base")
    engine2 = _make_engine(f"sqlite:///{db_file}")
    tables_after = set(inspect(engine2).get_table_names())
    assert "staff_profiles" not in tables_after
    engine2.dispose()
    get_settings.cache_clear()


def test_db_check_constraints_and_partial_unique_index(db: Session, actors, catalogue):
    # CheckConstraint: validity_period_days > 0
    bad_type = CredentialType(
        code="BAD_DAYS",
        name="Bad Validity",
        category="Test",
        description="Should fail DB constraint.",
        validity_period_days=0,
    )
    db.add(bad_type)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # CheckConstraint: expiry_date >= issue_date
    ed1 = actors["staff_ed1"]
    bad_cred = StaffCredential(
        staff_id=ed1.id,
        credential_type_id=catalogue["rn"].id,
        issue_date=date(2026, 5, 10),
        expiry_date=date(2026, 5, 1),
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.PENDING,
    )
    db.add(bad_cred)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # Partial unique index: two PENDING credentials for same staff + type
    c1 = StaffCredential(
        staff_id=ed1.id,
        credential_type_id=catalogue["rn"].id,
        issue_date=date(2026, 5, 1),
        expiry_date=date(2027, 5, 1),
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.PENDING,
    )
    db.add(c1)
    db.commit()

    c2 = StaffCredential(
        staff_id=ed1.id,
        credential_type_id=catalogue["rn"].id,
        issue_date=date(2026, 5, 2),
        expiry_date=date(2027, 5, 2),
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.PENDING,
    )
    db.add(c2)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
