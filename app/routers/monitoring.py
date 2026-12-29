"""Daily monitoring and recording deaths."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_user, log, require_edit
from ..config import STUDY_ENDPOINT_AGE_DAYS
from ..database import get_db
from ..helpers import (
    csv_response,
    form_bool,
    form_date,
    form_float,
    form_int,
    form_str,
    render,
)
from ..models import Animal, Necropsy, Observation, User
from ..protocol import (
    BODY_CONDITION_SCORES,
    DEATH_TYPES,
    EUTHANASIA_METHODS,
    OBSERVATION_ACTIONS,
)
from .necropsy import ensure_organ_exams, generate_samples

router = APIRouter(prefix="/monitoring")


@router.get("")
def monitoring_home(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    today = date.today()

    recent = db.scalars(
        select(Observation)
        .options(selectinload(Observation.animal))
        .order_by(Observation.observed_on.desc(), Observation.id.desc())
        .limit(40)
    ).all()

    flagged = db.scalars(
        select(Observation)
        .options(selectinload(Observation.animal))
        .where(Observation.action.in_(("euthanize", "recheck tomorrow", "monitor")))
        .order_by(Observation.observed_on.desc(), Observation.id.desc())
        .limit(25)
    ).all()
    flagged = [o for o in flagged if o.animal and o.animal.status == "alive"]

    cutoff_due = today - timedelta(days=STUDY_ENDPOINT_AGE_DAYS)
    cutoff_soon = today - timedelta(days=STUDY_ENDPOINT_AGE_DAYS - 60)
    endpoint_due = db.scalars(
        select(Animal)
        .options(selectinload(Animal.group))
        .where(Animal.status == "alive", Animal.dob.is_not(None), Animal.dob <= cutoff_soon)
        .order_by(Animal.dob)
        .limit(60)
    ).all()

    deaths_awaiting = db.scalars(
        select(Animal)
        .options(selectinload(Animal.group))
        .outerjoin(Necropsy, Necropsy.animal_id == Animal.id)
        .where(Animal.status.in_(("dead", "euthanized")), Necropsy.id.is_(None))
        .order_by(Animal.death_date.desc().nulls_last())
        .limit(40)
    ).all()

    observations_today = db.scalar(
        select(func.count()).select_from(Observation).where(Observation.observed_on == today)
    ) or 0

    return render(
        request,
        "monitoring/home.html",
        {
            "recent": recent,
            "flagged": flagged,
            "endpoint_due": endpoint_due,
            "deaths_awaiting": deaths_awaiting,
            "observations_today": observations_today,
            "endpoint_age": STUDY_ENDPOINT_AGE_DAYS,
            "cutoff_due": cutoff_due,
            "body_condition_scores": BODY_CONDITION_SCORES,
            "actions": OBSERVATION_ACTIONS,
        },
    )


@router.get("/observe")
def observe_form(
    request: Request,
    animal: int | None = None,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    target = db.get(Animal, animal) if animal else None
    return render(
        request,
        "monitoring/observe.html",
        {
            "animal": target,
            "body_condition_scores": BODY_CONDITION_SCORES,
            "actions": OBSERVATION_ACTIONS,
        },
    )


@router.post("/observe")
async def observe_submit(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    animal_id = form_int(form, "animal_id")
    animal = db.get(Animal, animal_id) if animal_id else None
    if animal is None:
        return RedirectResponse("/monitoring/observe?err=Choose+an+animal.", status_code=303)

    observation = Observation(
        animal_id=animal.id,
        observed_on=form_date(form, "observed_on") or date.today(),
        observer=form_str(form, "observer") or user.display_name,
        body_weight_g=form_float(form, "body_weight_g"),
        body_condition_score=form_int(form, "body_condition_score"),
        palpable_mass=form_bool(form, "palpable_mass"),
        mass_location=form_str(form, "mass_location"),
        mass_size_mm=form_float(form, "mass_size_mm"),
        findings=form_str(form, "findings"),
        action=form_str(form, "action") or "none",
        created_by=user.username,
    )
    db.add(observation)
    db.flush()
    log(db, user, "create", "observation", observation.id, f"mouse {animal.label}")
    db.commit()

    if form_str(form, "then") == "another":
        return RedirectResponse(
            "/monitoring/observe?msg=Observation+recorded+for+mouse+" + animal.label,
            status_code=303,
        )
    return RedirectResponse(
        f"/animals/{animal.id}?msg=Observation+recorded.", status_code=303
    )


@router.get("/death")
def death_form(
    request: Request,
    animal: int | None = None,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    target = db.get(Animal, animal) if animal else None
    return render(
        request,
        "monitoring/death.html",
        {
            "animal": target,
            "death_types": DEATH_TYPES,
            "euthanasia_methods": EUTHANASIA_METHODS,
            "endpoint_age": STUDY_ENDPOINT_AGE_DAYS,
        },
    )


@router.post("/death")
async def death_submit(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    animal_id = form_int(form, "animal_id")
    animal = db.get(Animal, animal_id) if animal_id else None
    if animal is None:
        return RedirectResponse("/monitoring/death?err=Choose+an+animal.", status_code=303)

    death_date = form_date(form, "death_date") or date.today()
    death_type = form_str(form, "death_type") or "unknown"

    if animal.dob and death_date < animal.dob:
        return RedirectResponse(
            f"/monitoring/death?animal={animal.id}"
            f"&err=The+date+of+death+is+before+the+date+of+birth.",
            status_code=303,
        )

    animal.death_date = death_date
    animal.death_type = death_type
    animal.death_notes = form_str(form, "death_notes")
    animal.status = "euthanized" if death_type.startswith("euthanized") else "dead"
    animal.on_study = False

    created_necropsy = False
    if form_bool(form, "start_necropsy"):
        existing = db.scalar(select(Necropsy).where(Necropsy.animal_id == animal.id))
        if existing is None:
            necropsy = Necropsy(
                animal_id=animal.id,
                necropsy_date=form_date(form, "necropsy_date") or death_date,
                euthanasia_method=form_str(form, "euthanasia_method"),
                prosector=form_str(form, "prosector") or user.display_name,
                created_by=user.username,
            )
            db.add(necropsy)
            db.flush()
            # Same setup as starting a necropsy from the worklist, otherwise
            # the bench form opens with an empty organ checklist and no samples.
            ensure_organ_exams(db, necropsy, animal)
            generate_samples(db, necropsy, animal)
            created_necropsy = True

    log(
        db,
        user,
        "update",
        "animal",
        animal.id,
        f"recorded death of mouse {animal.label} on {death_date} ({death_type})",
    )
    db.commit()

    if created_necropsy:
        return RedirectResponse(
            f"/necropsy/{animal.id}?msg=Death+recorded+and+necropsy+started.",
            status_code=303,
        )
    return RedirectResponse(f"/animals/{animal.id}?msg=Death+recorded.", status_code=303)


@router.get("/export.csv")
def export_observations(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            Animal.mouse_id,
            Animal.sex,
            Observation.observed_on,
            Observation.observer,
            Observation.body_weight_g,
            Observation.body_condition_score,
            Observation.palpable_mass,
            Observation.mass_location,
            Observation.mass_size_mm,
            Observation.findings,
            Observation.action,
        )
        .join(Animal, Animal.id == Observation.animal_id)
        .order_by(Animal.mouse_id, Observation.observed_on)
    ).all()
    header = [
        "mouse_id", "sex", "observed_on", "observer", "body_weight_g",
        "body_condition_score", "palpable_mass", "mass_location", "mass_size_mm",
        "findings", "action",
    ]
    return csv_response("observations.csv", header, rows)
