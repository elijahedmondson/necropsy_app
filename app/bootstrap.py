"""First-run setup: create tables, seed the vocabulary, create an admin."""
from __future__ import annotations

import os
import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import hash_password
from .database import Base, SessionLocal, engine
from .models import Cohort, Diagnosis, User
from .vocabulary import SEED_DIAGNOSES

DEFAULT_ADMIN_USERNAME = os.environ.get("NECROPSY_ADMIN_USER", "admin")


def create_tables() -> None:
    Base.metadata.create_all(bind=engine)


def seed_diagnoses(db: Session) -> int:
    existing = {
        (term, organ)
        for term, organ in db.execute(select(Diagnosis.term, Diagnosis.organ)).all()
    }
    added = 0
    for term, system, organ, category, malignancy, tumor_class in SEED_DIAGNOSES:
        if (term, organ) in existing:
            continue
        db.add(
            Diagnosis(
                term=term,
                organ_system=system,
                organ=organ,
                category=category,
                malignancy=malignancy,
                tumor_class=tumor_class,
            )
        )
        existing.add((term, organ))
        added += 1
    if added:
        db.commit()
    return added


def ensure_admin(db: Session) -> tuple[str, str] | None:
    """Create the first administrator if no users exist.

    Returns (username, password) when an account was created so the caller can
    print the password once. The password comes from NECROPSY_ADMIN_PASSWORD
    when set, otherwise it is generated.
    """
    if db.scalar(select(func.count()).select_from(User)):
        return None
    password = os.environ.get("NECROPSY_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
    user = User(
        username=DEFAULT_ADMIN_USERNAME,
        full_name="Study Administrator",
        password_hash=hash_password(password),
        role="admin",
        site="",
        must_change_password=True,
    )
    db.add(user)
    db.commit()
    return DEFAULT_ADMIN_USERNAME, password


def ensure_default_cohort(db: Session) -> Cohort:
    cohort = db.scalar(select(Cohort).order_by(Cohort.id))
    if cohort:
        return cohort
    cohort = Cohort(
        name="NSRL / BNL 2026",
        facility="Brookhaven National Laboratory (NSRL)",
        description=(
            "HS/Npt mice shipped to BNL for acute gamma, GCRsim and 56Fe exposures, "
            "with matched sham-irradiated controls."
        ),
    )
    db.add(cohort)
    db.commit()
    return cohort


def bootstrap() -> tuple[str, str] | None:
    create_tables()
    with SessionLocal() as db:
        seed_diagnoses(db)
        ensure_default_cohort(db)
        return ensure_admin(db)
