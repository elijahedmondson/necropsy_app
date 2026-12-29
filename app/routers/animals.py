"""Animal registry: list, search, detail and editing."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_user, log, require_admin, require_edit
from ..config import STUDY_ENDPOINT_AGE_DAYS
from ..database import get_db
from ..helpers import (
    csv_response,
    form_bool,
    form_date,
    form_int,
    form_str,
    paginate,
    render,
)
from ..models import (
    Animal,
    Cohort,
    EchoExam,
    HistopathFinding,
    Irradiation,
    Necropsy,
    Observation,
    RadiationGroup,
    Sample,
    User,
)
from ..protocol import (
    ANIMAL_STATUSES,
    COAT_COLORS,
    DEATH_TYPES,
    EAR_NOTCHES,
    SEXES,
    decode_tattoo,
)

router = APIRouter(prefix="/animals")

PER_PAGE = 50


def _filtered_query(params, db: Session):
    """Build the animal query from query-string filters."""
    stmt = select(Animal)
    filters = []

    search = (params.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        conditions = [
            Animal.cage_card.ilike(like),
            Animal.family.ilike(like),
            Animal.comments.ilike(like),
            Animal.tattoo.ilike(like),
        ]
        # A bare number, or a tattoo such as F24, should find that mouse.
        numeric = None
        if search.isdigit():
            numeric = int(search)
        else:
            numeric = decode_tattoo(search)
        if numeric is not None:
            conditions.append(Animal.mouse_id == numeric)
        filters.append(or_(*conditions))

    sex = params.get("sex")
    if sex in SEXES:
        filters.append(Animal.sex == sex)

    status = params.get("status")
    if status in ANIMAL_STATUSES:
        filters.append(Animal.status == status)
    elif status == "on study":
        filters.append(Animal.on_study.is_(True))

    group_id = params.get("group")
    if group_id and group_id.isdigit():
        filters.append(Animal.group_id == int(group_id))

    cohort_id = params.get("cohort")
    if cohort_id and cohort_id.isdigit():
        filters.append(Animal.cohort_id == int(cohort_id))

    if params.get("satellite") == "1":
        filters.append(Animal.biobank_satellite.is_(True))
    if params.get("echo") == "1":
        filters.append(Animal.echo_subset.is_(True))

    if params.get("needs_necropsy") == "1":
        stmt = stmt.outerjoin(Necropsy, Necropsy.animal_id == Animal.id)
        filters.append(Animal.status.in_(("dead", "euthanized")))
        filters.append(Necropsy.id.is_(None))

    if filters:
        stmt = stmt.where(*filters)
    return stmt


SORTS = {
    "id": Animal.mouse_id,
    "dob": Animal.dob,
    "death": Animal.death_date,
    "cage": Animal.cage_card,
    "status": Animal.status,
}


@router.get("")
def list_animals(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    params = request.query_params
    stmt = _filtered_query(params, db)

    total = db.scalar(
        select(func.count()).select_from(stmt.subquery())
    ) or 0
    page = int(params.get("page") or 1)
    pager = paginate(total, page, PER_PAGE)

    sort_key = params.get("sort") or "id"
    column = SORTS.get(sort_key, Animal.mouse_id)
    direction = params.get("dir") or "asc"
    order = column.desc() if direction == "desc" else column.asc()

    animals = db.scalars(
        stmt.options(selectinload(Animal.group), selectinload(Animal.necropsy))
        .order_by(order, Animal.id)
        .offset(pager["offset"])
        .limit(PER_PAGE)
    ).all()

    groups = db.scalars(
        select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()
    cohorts = db.scalars(select(Cohort).order_by(Cohort.name)).all()

    return render(
        request,
        "animals/list.html",
        {
            "animals": animals,
            "groups": groups,
            "cohorts": cohorts,
            "pager": pager,
            "params": params,
            "sort_key": sort_key,
            "direction": direction,
            "endpoint_age": STUDY_ENDPOINT_AGE_DAYS,
        },
    )


@router.get("/export.csv")
def export_animals(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = _filtered_query(request.query_params, db)
    animals = db.scalars(
        stmt.options(selectinload(Animal.group), selectinload(Animal.cohort)).order_by(
            Animal.sex, Animal.mouse_id
        )
    ).all()

    header = [
        "mouse_id", "sex", "group", "radiation_type", "dose_cgy", "dose_rate",
        "cohort", "dob", "family", "generation", "coat", "ear_notch", "cage_card",
        "crate", "status", "on_study", "death_date", "age_at_death_days",
        "death_type", "biobank_satellite", "echo_subset", "exclusion_reason",
        "comments", "source_row",
    ]
    rows = []
    for a in animals:
        g = a.group
        rows.append([
            a.mouse_id, a.sex, g.code if g else "", g.radiation_type if g else "",
            g.dose_cgy if g else "", g.dose_rate if g else "",
            a.cohort.name if a.cohort else "", a.dob, a.family, a.generation,
            a.coat, a.ear_notch, a.cage_card, a.crate, a.status,
            int(a.on_study), a.death_date, a.age_at_death_days, a.death_type,
            int(a.biobank_satellite), int(a.echo_subset), a.exclusion_reason,
            a.comments, a.source_row,
        ])
    return csv_response("animals.csv", header, rows)


@router.get("/new")
def new_animal_form(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    groups = db.scalars(
        select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()
    cohorts = db.scalars(select(Cohort).order_by(Cohort.name)).all()
    return render(
        request,
        "animals/edit.html",
        {
            "animal": None,
            "groups": groups,
            "cohorts": cohorts,
            "coat_colors": COAT_COLORS,
            "ear_notches": EAR_NOTCHES,
        },
    )


@router.get("/search")
def search_animals(
    request: Request,
    q: str = "",
    alive_only: int = 0,
    limit: int = 12,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Type-ahead lookup used by the animal picker."""
    term = (q or "").strip()
    if len(term) < 1:
        return JSONResponse([])

    like = f"%{term}%"
    conditions = [Animal.cage_card.ilike(like), Animal.tattoo.ilike(like)]
    numeric = int(term) if term.isdigit() else decode_tattoo(term)
    if numeric is not None:
        conditions.append(Animal.mouse_id == numeric)
        # Also match a partial ID typed from the left, e.g. "18" -> 180, 1800.
        conditions.append(cast(Animal.mouse_id, String).like(f"{term}%"))

    stmt = (
        select(Animal)
        .options(selectinload(Animal.group))
        .where(or_(*conditions))
    )
    if alive_only:
        stmt = stmt.where(Animal.status == "alive")

    animals = db.scalars(
        stmt.order_by(Animal.mouse_id).limit(max(1, min(limit, 40)))
    ).all()

    return JSONResponse([
        {
            "id": a.id,
            "label": a.label,
            "sex": a.sex,
            "group": a.group.code if a.group else "",
            "cage": a.cage_card,
            "status": a.status,
            "age": a.current_age_days if a.status == "alive" else a.age_at_death_days,
        }
        for a in animals
    ])


@router.get("/{animal_id}")
def animal_detail(
    animal_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    animal = db.get(Animal, animal_id)
    if animal is None:
        return render(
            request, "error.html", {"code": 404, "message": "No such animal."}, 404
        )

    observations = db.scalars(
        select(Observation)
        .where(Observation.animal_id == animal_id)
        .order_by(Observation.observed_on.desc(), Observation.id.desc())
        .limit(25)
    ).all()
    irradiations = db.scalars(
        select(Irradiation)
        .where(Irradiation.animal_id == animal_id)
        .order_by(Irradiation.exposure_date)
    ).all()
    samples = db.scalars(
        select(Sample).where(Sample.animal_id == animal_id).order_by(Sample.sort_order, Sample.id)
    ).all()
    findings = db.scalars(
        select(HistopathFinding)
        .options(selectinload(HistopathFinding.diagnosis))
        .where(HistopathFinding.animal_id == animal_id)
        .order_by(HistopathFinding.organ, HistopathFinding.id)
    ).all()
    echo_exams = db.scalars(
        select(EchoExam).where(EchoExam.animal_id == animal_id).order_by(EchoExam.exam_date)
    ).all()

    return render(
        request,
        "animals/detail.html",
        {
            "animal": animal,
            "observations": observations,
            "irradiations": irradiations,
            "samples": samples,
            "findings": findings,
            "echo_exams": echo_exams,
            "endpoint_age": STUDY_ENDPOINT_AGE_DAYS,
            "death_types": DEATH_TYPES,
        },
    )


@router.get("/{animal_id}/edit")
def edit_animal_form(
    animal_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    animal = db.get(Animal, animal_id)
    if animal is None:
        return render(request, "error.html", {"code": 404, "message": "No such animal."}, 404)
    groups = db.scalars(
        select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()
    cohorts = db.scalars(select(Cohort).order_by(Cohort.name)).all()
    return render(
        request,
        "animals/edit.html",
        {
            "animal": animal,
            "groups": groups,
            "cohorts": cohorts,
            "coat_colors": COAT_COLORS,
            "ear_notches": EAR_NOTCHES,
        },
    )


@router.post("/save")
async def save_animal(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    animal_id = form_int(form, "animal_id")
    animal = db.get(Animal, animal_id) if animal_id else None
    is_new = animal is None

    mouse_id = form_int(form, "mouse_id")
    sex = form_str(form, "sex") or "Female"

    # Check for a clash on both paths. Doing it only when creating left the
    # edit path to fail on the unique constraint at flush time.
    if mouse_id is not None:
        clash = db.scalar(select(Animal).where(Animal.mouse_id == mouse_id))
        if clash is not None and (animal is None or clash.id != animal.id):
            back = f"/animals/{animal.id}/edit" if animal else "/animals/new"
            return RedirectResponse(
                f"{back}?err=Mouse+ID+{mouse_id}+is+already+used+by+record+"
                f"%23{clash.id}+({clash.sex}).",
                status_code=303,
            )

    if is_new:
        animal = Animal(sex=sex)
        db.add(animal)

    animal.mouse_id = mouse_id
    animal.sex = sex
    animal.tattoo = form_str(form, "tattoo")
    animal.group_id = form_int(form, "group_id")
    animal.cohort_id = form_int(form, "cohort_id")
    animal.dob = form_date(form, "dob")
    animal.family = form_str(form, "family")
    animal.generation = form_str(form, "generation")
    animal.coat = form_str(form, "coat")
    animal.ear_notch = form_str(form, "ear_notch")
    animal.cage_card = form_str(form, "cage_card")
    animal.crate = form_str(form, "crate")
    animal.shipping_compartment = form_str(form, "shipping_compartment")
    animal.current_room = form_str(form, "current_room")
    animal.biobank_satellite = form_bool(form, "biobank_satellite")
    animal.echo_subset = form_bool(form, "echo_subset")
    animal.comments = form_str(form, "comments")

    status = form_str(form, "status") or "alive"
    animal.status = status
    animal.on_study = status == "alive"
    animal.death_date = form_date(form, "death_date")
    animal.death_type = form_str(form, "death_type")
    animal.death_notes = form_str(form, "death_notes")
    animal.exclusion_reason = form_str(form, "exclusion_reason")
    if status == "excluded":
        animal.on_study = False

    db.flush()
    log(
        db,
        user,
        "create" if is_new else "update",
        "animal",
        animal.id,
        f"mouse {animal.label}",
    )
    db.commit()
    return RedirectResponse(f"/animals/{animal.id}?msg=Animal+saved.", status_code=303)


@router.post("/{animal_id}/delete")
def delete_animal(
    animal_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    animal = db.get(Animal, animal_id)
    if animal is None:
        return RedirectResponse("/animals?err=No+such+animal.", status_code=303)
    label = animal.label
    log(db, user, "delete", "animal", animal_id, f"deleted mouse {label} and all its records")
    db.delete(animal)
    db.commit()
    return RedirectResponse(f"/animals?msg=Mouse+{label}+deleted.", status_code=303)
