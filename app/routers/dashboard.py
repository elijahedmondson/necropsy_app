"""Study dashboard."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..config import STUDY_ENDPOINT_AGE_DAYS
from ..database import get_db
from ..helpers import render
from ..models import (
    Animal,
    HistopathFinding,
    Necropsy,
    RadiationGroup,
    Sample,
    User,
)

router = APIRouter()


@router.get("/")
def dashboard(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    today = date.today()

    total = db.scalar(select(func.count()).select_from(Animal)) or 0
    alive = db.scalar(
        select(func.count()).select_from(Animal).where(Animal.status == "alive")
    ) or 0
    on_study = db.scalar(
        select(func.count()).select_from(Animal).where(Animal.on_study.is_(True))
    ) or 0
    excluded = db.scalar(
        select(func.count()).select_from(Animal).where(Animal.status == "excluded")
    ) or 0
    died = db.scalar(
        select(func.count())
        .select_from(Animal)
        .where(Animal.status.in_(("dead", "euthanized")))
    ) or 0

    by_sex = dict(
        db.execute(
            select(Animal.sex, func.count())
            .where(Animal.status == "alive")
            .group_by(Animal.sex)
        ).all()
    )

    # Necropsy pipeline
    necropsy_counts = dict(
        db.execute(select(Necropsy.status, func.count()).group_by(Necropsy.status)).all()
    )
    total_necropsies = sum(necropsy_counts.values())

    # Animals that died but have no necropsy record yet.
    awaiting_necropsy = db.scalar(
        select(func.count())
        .select_from(Animal)
        .outerjoin(Necropsy, Necropsy.animal_id == Animal.id)
        .where(
            Animal.status.in_(("dead", "euthanized")),
            Necropsy.id.is_(None),
        )
    ) or 0

    # Approaching the 800 day endpoint.
    horizon_days = 60
    cutoff_dob_soon = today - timedelta(days=STUDY_ENDPOINT_AGE_DAYS - horizon_days)
    cutoff_dob_due = today - timedelta(days=STUDY_ENDPOINT_AGE_DAYS)
    approaching = db.scalar(
        select(func.count())
        .select_from(Animal)
        .where(
            Animal.status == "alive",
            Animal.dob.is_not(None),
            Animal.dob <= cutoff_dob_soon,
            Animal.dob > cutoff_dob_due,
        )
    ) or 0
    at_endpoint = db.scalar(
        select(func.count())
        .select_from(Animal)
        .where(Animal.status == "alive", Animal.dob.is_not(None), Animal.dob <= cutoff_dob_due)
    ) or 0

    samples_collected = db.scalar(
        select(func.count()).select_from(Sample).where(Sample.collected.is_(True))
    ) or 0
    samples_unlocated = db.scalar(
        select(func.count())
        .select_from(Sample)
        .where(
            Sample.collected.is_(True),
            Sample.freezer == "",
            Sample.box == "",
            Sample.sample_type != "FFPE cassette",
        )
    ) or 0

    diagnoses_recorded = db.scalar(
        select(func.count()).select_from(HistopathFinding)
    ) or 0
    animals_with_diagnosis = db.scalar(
        select(func.count(func.distinct(HistopathFinding.animal_id)))
    ) or 0
    necropsies_done = (
        necropsy_counts.get("complete", 0)
        + necropsy_counts.get("trimmed", 0)
        + necropsy_counts.get("submitted", 0)
        + necropsy_counts.get("reviewed", 0)
    )
    awaiting_histopath = max(0, necropsies_done - animals_with_diagnosis)

    # Enrollment by group.
    group_rows = db.execute(
        select(
            RadiationGroup.id,
            RadiationGroup.code,
            RadiationGroup.label,
            RadiationGroup.facility,
            RadiationGroup.sort_order,
            Animal.sex,
            Animal.status,
            func.count(Animal.id),
        )
        .outerjoin(Animal, Animal.group_id == RadiationGroup.id)
        .group_by(
            RadiationGroup.id,
            RadiationGroup.code,
            RadiationGroup.label,
            RadiationGroup.facility,
            RadiationGroup.sort_order,
            Animal.sex,
            Animal.status,
        )
        .order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()

    groups: dict[int, dict] = {}
    for gid, code, label, facility, order, sex, status, count in group_rows:
        entry = groups.setdefault(
            gid,
            {
                "code": code,
                "label": label,
                "facility": facility,
                "order": order,
                "male": 0,
                "female": 0,
                "alive": 0,
                "died": 0,
                "total": 0,
            },
        )
        if sex is None:
            continue
        entry["total"] += count
        if sex == "Male":
            entry["male"] += count
        elif sex == "Female":
            entry["female"] += count
        if status == "alive":
            entry["alive"] += count
        elif status in ("dead", "euthanized"):
            entry["died"] += count
    group_list = sorted(groups.values(), key=lambda g: (g["order"], g["code"]))

    recent_necropsies = db.scalars(
        select(Necropsy).order_by(Necropsy.created_at.desc()).limit(8)
    ).all()

    due_animals = db.scalars(
        select(Animal)
        .where(Animal.status == "alive", Animal.dob.is_not(None), Animal.dob <= cutoff_dob_soon)
        .order_by(Animal.dob)
        .limit(10)
    ).all()

    return render(
        request,
        "dashboard.html",
        {
            "total": total,
            "alive": alive,
            "on_study": on_study,
            "excluded": excluded,
            "died": died,
            "by_sex": by_sex,
            "necropsy_counts": necropsy_counts,
            "total_necropsies": total_necropsies,
            "awaiting_necropsy": awaiting_necropsy,
            "approaching": approaching,
            "at_endpoint": at_endpoint,
            "horizon_days": horizon_days,
            "endpoint_age": STUDY_ENDPOINT_AGE_DAYS,
            "samples_collected": samples_collected,
            "samples_unlocated": samples_unlocated,
            "diagnoses_recorded": diagnoses_recorded,
            "animals_with_diagnosis": animals_with_diagnosis,
            "awaiting_histopath": awaiting_histopath,
            "group_list": group_list,
            "recent_necropsies": recent_necropsies,
            "due_animals": due_animals,
        },
    )
