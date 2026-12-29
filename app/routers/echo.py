"""Serial echocardiography (the optional cardiovascular deliverable)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_user, log, require_edit
from ..config import ECHO_TARGET_PER_SEX_PER_GROUP
from ..database import get_db
from ..echo_calc import ALL_DIRECT_FIELDS, CALCULATED_FIELDS, DIRECT_FIELD_GROUPS
from ..helpers import csv_response, form_date, form_float, form_int, form_str, render
from ..models import Animal, EchoExam, RadiationGroup, User
from ..protocol import ECHO_TIMEPOINTS

router = APIRouter(prefix="/echo")


@router.get("")
def echo_home(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    params = request.query_params

    subset = db.scalars(
        select(Animal)
        .options(selectinload(Animal.group), selectinload(Animal.echo_exams))
        .where(Animal.echo_subset.is_(True))
        .order_by(Animal.sex, Animal.mouse_id)
    ).all()

    group_filter = params.get("group")
    if group_filter and group_filter.isdigit():
        subset = [a for a in subset if a.group_id == int(group_filter)]

    # Coverage: how many exams exist at each timepoint, by group and sex.
    coverage: dict[tuple[int | None, str], dict[str, int]] = {}
    for animal in subset:
        key = (animal.group_id, animal.sex)
        entry = coverage.setdefault(
            key, {"enrolled": 0, **{tp: 0 for tp in ECHO_TIMEPOINTS}}
        )
        entry["enrolled"] += 1
        for exam in animal.echo_exams:
            if exam.timepoint in entry:
                entry[exam.timepoint] += 1

    groups = {
        g.id: g
        for g in db.scalars(
            select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
        ).all()
    }

    coverage_rows = []
    for (group_id, sex), counts in sorted(
        coverage.items(),
        key=lambda item: (
            groups[item[0][0]].sort_order if item[0][0] in groups else 999,
            item[0][1],
        ),
    ):
        coverage_rows.append(
            {
                "group": groups.get(group_id),
                "sex": sex,
                "counts": counts,
                "target": ECHO_TARGET_PER_SEX_PER_GROUP,
            }
        )

    total_exams = db.scalar(select(func.count()).select_from(EchoExam)) or 0

    return render(
        request,
        "echo/home.html",
        {
            "subset": subset,
            "coverage_rows": coverage_rows,
            "timepoints": ECHO_TIMEPOINTS,
            "groups": list(groups.values()),
            "params": params,
            "total_exams": total_exams,
            "target": ECHO_TARGET_PER_SEX_PER_GROUP,
        },
    )


@router.get("/exam")
def exam_form(
    request: Request,
    animal: int | None = None,
    exam: int | None = None,
    timepoint: str = "",
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    record = db.get(EchoExam, exam) if exam else None
    target = db.get(Animal, record.animal_id if record else animal) if (record or animal) else None

    existing_timepoints = set()
    if target:
        existing_timepoints = {
            tp
            for (tp,) in db.execute(
                select(EchoExam.timepoint).where(EchoExam.animal_id == target.id)
            ).all()
        }
        if record:
            existing_timepoints.discard(record.timepoint)

    return render(
        request,
        "echo/exam.html",
        {
            "animal": target,
            "exam": record,
            "preset_timepoint": timepoint,
            "timepoints": ECHO_TIMEPOINTS,
            "existing_timepoints": existing_timepoints,
            "field_groups": DIRECT_FIELD_GROUPS,
            "calculated_fields": CALCULATED_FIELDS,
        },
    )


@router.post("/exam/save")
async def exam_save(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    exam_id = form_int(form, "exam_id")
    animal_id = form_int(form, "animal_id")
    timepoint = form_str(form, "timepoint")

    if not animal_id or not timepoint:
        return RedirectResponse(
            "/echo/exam?err=Choose+an+animal+and+a+timepoint.", status_code=303
        )
    animal = db.get(Animal, animal_id)
    if animal is None:
        return RedirectResponse("/echo?err=No+such+animal.", status_code=303)

    exam = db.get(EchoExam, exam_id) if exam_id else None
    if exam is None:
        clash = db.scalar(
            select(EchoExam).where(
                EchoExam.animal_id == animal_id, EchoExam.timepoint == timepoint
            )
        )
        if clash is not None:
            return RedirectResponse(
                f"/echo/exam?exam={clash.id}"
                f"&err=An+exam+already+exists+at+that+timepoint.+Opened+for+editing.",
                status_code=303,
            )
        exam = EchoExam(animal_id=animal_id, timepoint=timepoint, created_by=user.username)
        db.add(exam)

    exam.animal_id = animal_id
    exam.timepoint = timepoint
    exam.exam_date = form_date(form, "exam_date") or date.today()
    exam.operator = form_str(form, "operator") or user.display_name
    exam.quality = form_str(form, "quality")
    exam.notes = form_str(form, "notes")

    for field in ALL_DIRECT_FIELDS:
        setattr(exam, field, form_float(form, field))

    exam.recalculate()

    db.flush()
    log(db, user, "create" if exam_id is None else "update", "echo_exam", exam.id,
        f"mouse {animal.label}, {timepoint}")
    db.commit()
    return RedirectResponse(
        f"/echo/animal/{animal_id}?msg=Exam+saved.", status_code=303
    )


@router.get("/animal/{animal_id}")
def animal_exams(
    animal_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    animal = db.get(Animal, animal_id)
    if animal is None:
        return render(request, "error.html", {"code": 404, "message": "No such animal."}, 404)
    exams = db.scalars(
        select(EchoExam).where(EchoExam.animal_id == animal_id).order_by(EchoExam.exam_date)
    ).all()
    # Order exams along the protocol timeline rather than by entry order.
    order = {tp: i for i, tp in enumerate(ECHO_TIMEPOINTS)}
    exams.sort(key=lambda e: (order.get(e.timepoint, 99), e.exam_date or date.min))

    return render(
        request,
        "echo/animal.html",
        {
            "animal": animal,
            "exams": exams,
            "timepoints": ECHO_TIMEPOINTS,
            "field_groups": DIRECT_FIELD_GROUPS,
            "calculated_fields": CALCULATED_FIELDS,
        },
    )


@router.post("/exam/{exam_id}/delete")
def exam_delete(
    exam_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    exam = db.get(EchoExam, exam_id)
    if exam is None:
        return RedirectResponse("/echo?err=No+such+exam.", status_code=303)
    animal_id = exam.animal_id
    log(db, user, "delete", "echo_exam", exam_id, exam.timepoint)
    db.delete(exam)
    db.commit()
    return RedirectResponse(f"/echo/animal/{animal_id}?msg=Exam+removed.", status_code=303)


@router.post("/enroll")
async def enroll(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    """Add or remove animals from the echocardiography subset."""
    form = await request.form()
    raw = form_str(form, "mouse_ids")
    action = form_str(form, "action") or "add"

    ids: list[int] = []
    for token in raw.replace(",", " ").split():
        if token.isdigit():
            ids.append(int(token))
    if not ids:
        return RedirectResponse("/echo?err=List+some+mouse+IDs.", status_code=303)

    animals = db.scalars(select(Animal).where(Animal.mouse_id.in_(ids))).all()
    found = {a.mouse_id for a in animals}
    missing = sorted(set(ids) - found)

    for animal in animals:
        animal.echo_subset = action == "add"

    log(db, user, "update", "echo_subset", "", f"{action} {len(animals)} animal(s)")
    db.commit()

    message = f"msg={len(animals)}+animal(s)+{'added+to' if action == 'add' else 'removed+from'}+the+echo+subset."
    if missing:
        message += f"&err=Not+found:+{'+'.join(str(m) for m in missing[:10])}"
    return RedirectResponse(f"/echo?{message}", status_code=303)


@router.get("/export.csv")
def export_echo(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    exams = db.scalars(
        select(EchoExam)
        .options(selectinload(EchoExam.animal).selectinload(Animal.group))
        .order_by(EchoExam.animal_id, EchoExam.exam_date)
    ).all()

    header = [
        "mouse_id", "sex", "group", "radiation_type", "dose_cgy", "dob",
        "timepoint", "exam_date", "age_days", "operator", "quality",
    ]
    header += ALL_DIRECT_FIELDS
    header += [f for f, _, _, _ in CALCULATED_FIELDS]
    header += ["notes"]

    rows = []
    for exam in exams:
        animal = exam.animal
        group = animal.group if animal else None
        age = None
        if animal and animal.dob and exam.exam_date:
            age = (exam.exam_date - animal.dob).days
        row = [
            animal.mouse_id if animal else "",
            animal.sex if animal else "",
            group.code if group else "",
            group.radiation_type if group else "",
            group.dose_cgy if group else "",
            animal.dob if animal else "",
            exam.timepoint,
            exam.exam_date,
            age,
            exam.operator,
            exam.quality,
        ]
        row += [getattr(exam, f) for f in ALL_DIRECT_FIELDS]
        row += [getattr(exam, f) for f, _, _, _ in CALCULATED_FIELDS]
        row += [exam.notes]
        rows.append(row)

    return csv_response("echocardiography.csv", header, rows)
