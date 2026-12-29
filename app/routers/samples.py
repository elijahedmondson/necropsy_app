"""Sample inventory and batch freezer-location assignment."""
from __future__ import annotations

import string
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_user, log, require_edit
from ..database import get_db
from ..helpers import csv_response, form_int, form_str, paginate, render
from ..models import Animal, RadiationGroup, Sample, User
from ..protocol import (
    PRESERVATION_METHODS,
    PROTOCOL_SETS,
    SAMPLE_DESTINATIONS,
    SAMPLE_TYPES,
)

router = APIRouter(prefix="/samples")

PER_PAGE = 100


def _filtered(params):
    stmt = select(Sample).join(Animal, Animal.id == Sample.animal_id)
    filters = []

    search = (params.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        conditions = [
            Sample.tissue.ilike(like),
            Sample.container_label.ilike(like),
            Sample.cassette_number.ilike(like),
            Sample.box.ilike(like),
            Sample.freezer.ilike(like),
        ]
        if search.isdigit():
            conditions.append(Animal.mouse_id == int(search))
        filters.append(or_(*conditions))

    for field, column in (
        ("type", Sample.sample_type),
        ("preservation", Sample.preservation),
        ("set", Sample.protocol_set),
        ("destination", Sample.destination),
    ):
        value = params.get(field)
        if value:
            filters.append(column == value)

    group = params.get("group")
    if group and group.isdigit():
        filters.append(Animal.group_id == int(group))

    sex = params.get("sex")
    if sex in ("Male", "Female"):
        filters.append(Animal.sex == sex)

    collected = params.get("collected")
    if collected == "1":
        filters.append(Sample.collected.is_(True))
    elif collected == "0":
        filters.append(Sample.collected.is_(False))

    located = params.get("located")
    if located == "0":
        filters.append(and_(Sample.freezer == "", Sample.box == ""))
    elif located == "1":
        filters.append(or_(Sample.freezer != "", Sample.box != ""))

    if params.get("shipped") == "0":
        filters.append(Sample.shipped_on.is_(None))
    elif params.get("shipped") == "1":
        filters.append(Sample.shipped_on.is_not(None))

    if filters:
        stmt = stmt.where(*filters)
    return stmt


@router.get("")
def sample_list(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    params = request.query_params
    stmt = _filtered(params)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pager = paginate(total, int(params.get("page") or 1), PER_PAGE)

    samples = db.scalars(
        stmt.options(selectinload(Sample.animal).selectinload(Animal.group))
        .order_by(Animal.mouse_id, Sample.sort_order, Sample.id)
        .offset(pager["offset"])
        .limit(PER_PAGE)
    ).all()

    groups = db.scalars(
        select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()

    summary = {
        "total": db.scalar(select(func.count()).select_from(Sample)) or 0,
        "collected": db.scalar(
            select(func.count()).select_from(Sample).where(Sample.collected.is_(True))
        ) or 0,
        "unlocated": db.scalar(
            select(func.count())
            .select_from(Sample)
            .where(
                Sample.collected.is_(True),
                Sample.freezer == "",
                Sample.box == "",
                Sample.sample_type != "FFPE cassette",
            )
        ) or 0,
        "shipped": db.scalar(
            select(func.count()).select_from(Sample).where(Sample.shipped_on.is_not(None))
        ) or 0,
    }

    return render(
        request,
        "samples/list.html",
        {
            "samples": samples,
            "pager": pager,
            "params": params,
            "groups": groups,
            "sample_types": SAMPLE_TYPES,
            "preservation_methods": PRESERVATION_METHODS,
            "protocol_sets": PROTOCOL_SETS,
            "destinations": SAMPLE_DESTINATIONS,
            "summary": summary,
        },
    )


# --------------------------------------------------------------------------
# Batch location assignment
# --------------------------------------------------------------------------


def _positions(rows: int, columns: int, start_index: int = 0):
    """Yield box positions A1, A2 ... in reading order."""
    letters = string.ascii_uppercase
    index = start_index
    while True:
        row = index // columns
        col = index % columns
        if row >= rows:
            return
        yield f"{letters[row % len(letters)]}{col + 1}"
        index += 1


@router.get("/locate")
def locate_form(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    params = request.query_params
    stmt = _filtered(params)
    # Default to the samples that actually need a location.
    if "collected" not in params and "located" not in params:
        stmt = stmt.where(
            Sample.collected.is_(True),
            Sample.freezer == "",
            Sample.box == "",
            Sample.sample_type != "FFPE cassette",
        )

    samples = db.scalars(
        stmt.options(selectinload(Sample.animal))
        .order_by(Animal.mouse_id, Sample.sort_order, Sample.id)
        .limit(200)
    ).all()

    existing_boxes = [
        b
        for (b,) in db.execute(
            select(Sample.box).where(Sample.box != "").distinct().order_by(Sample.box)
        ).all()
    ]
    existing_freezers = [
        f
        for (f,) in db.execute(
            select(Sample.freezer)
            .where(Sample.freezer != "")
            .distinct()
            .order_by(Sample.freezer)
        ).all()
    ]

    return render(
        request,
        "samples/locate.html",
        {
            "samples": samples,
            "params": params,
            "sample_types": SAMPLE_TYPES,
            "preservation_methods": PRESERVATION_METHODS,
            "existing_boxes": existing_boxes,
            "existing_freezers": existing_freezers,
        },
    )


@router.post("/locate")
async def locate_submit(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    ids = [int(v) for v in form.getlist("sample_ids") if str(v).isdigit()]
    if not ids:
        return RedirectResponse(
            "/samples/locate?err=No+samples+were+selected.", status_code=303
        )

    freezer = form_str(form, "freezer")
    box = form_str(form, "box")
    mode = form_str(form, "mode") or "auto"
    rows = form_int(form, "box_rows") or 9
    columns = form_int(form, "box_columns") or 9

    if not freezer and not box:
        return RedirectResponse(
            "/samples/locate?err=Give+a+freezer+or+a+box.", status_code=303
        )

    samples = db.scalars(select(Sample).where(Sample.id.in_(ids))).all()
    by_id = {s.id: s for s in samples}
    ordered = [by_id[i] for i in ids if i in by_id]

    today = date.today()
    assigned = 0

    if mode == "auto":
        # Continue numbering after whatever is already in this box.
        used = {
            p
            for (p,) in db.execute(
                select(Sample.position).where(
                    Sample.box == box, Sample.freezer == freezer, Sample.position != ""
                )
            ).all()
        }
        generator = _positions(rows, columns)
        for sample in ordered:
            position = next(generator, None)
            while position is not None and position in used:
                position = next(generator, None)
            if position is None:
                break
            sample.freezer = freezer
            sample.box = box
            sample.position = position
            sample.located_on = today
            sample.located_by = user.display_name
            used.add(position)
            assigned += 1
    else:
        for sample in ordered:
            position = form_str(form, f"position_{sample.id}")
            sample.freezer = freezer or sample.freezer
            sample.box = box or sample.box
            if position:
                sample.position = position
            sample.located_on = today
            sample.located_by = user.display_name
            assigned += 1

    log(
        db,
        user,
        "update",
        "sample_location",
        box or freezer,
        f"{assigned} sample(s) placed in {freezer} / {box}",
    )
    db.commit()

    overflow = len(ordered) - assigned
    message = f"msg={assigned}+sample(s)+placed+in+{box or freezer}."
    if overflow > 0:
        message = (
            f"err=Box+full:+{assigned}+placed,+{overflow}+left+over.+"
            f"Start+a+new+box+for+the+rest."
        )
    return RedirectResponse(f"/samples/locate?{message}", status_code=303)


@router.post("/{sample_id}/update")
async def update_sample(
    sample_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    sample = db.get(Sample, sample_id)
    if sample is None:
        return RedirectResponse("/samples?err=No+such+sample.", status_code=303)

    sample.freezer = form_str(form, "freezer")
    sample.box = form_str(form, "box")
    sample.position = form_str(form, "position")
    sample.container_label = form_str(form, "container_label")
    sample.cassette_number = form_str(form, "cassette_number")
    sample.notes = form_str(form, "notes")
    if sample.has_location and not sample.located_on:
        sample.located_on = date.today()
        sample.located_by = user.display_name

    log(db, user, "update", "sample", sample.id, sample.tissue)
    db.commit()
    back = form_str(form, "back") or "/samples"
    return RedirectResponse(f"{back}?msg=Sample+updated.", status_code=303)


@router.post("/ship")
async def ship_samples(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    ids = [int(v) for v in form.getlist("sample_ids") if str(v).isdigit()]
    destination = form_str(form, "shipped_to")
    when = date.today()
    if not ids or not destination:
        return RedirectResponse(
            "/samples?err=Select+samples+and+give+a+destination.", status_code=303
        )
    samples = db.scalars(select(Sample).where(Sample.id.in_(ids))).all()
    for sample in samples:
        sample.shipped_on = when
        sample.shipped_to = destination
    log(db, user, "update", "sample_shipment", destination, f"{len(samples)} sample(s)")
    db.commit()
    return RedirectResponse(
        f"/samples?msg={len(samples)}+sample(s)+marked+shipped+to+{destination}.",
        status_code=303,
    )


@router.get("/export.csv")
def export_samples(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # Rebuilt as an ORM query rather than reshaping the list query's columns,
    # which is fragile once joins are involved.
    stmt = _filtered(request.query_params)
    samples = db.scalars(
        stmt.options(selectinload(Sample.animal).selectinload(Animal.group)).order_by(
            Animal.mouse_id, Sample.sort_order, Sample.id
        )
    ).all()

    header = [
        "mouse_id", "sex", "group", "sample_type", "tissue", "laterality",
        "preservation", "protocol_set", "destination", "required", "collected",
        "collected_on", "collected_by", "not_collected_reason", "container_label",
        "cassette_number", "freezer", "box", "position", "shipped_on", "shipped_to",
        "notes",
    ]
    rows = []
    for s in samples:
        animal = s.animal
        group = animal.group if animal else None
        rows.append([
            animal.mouse_id if animal else "",
            animal.sex if animal else "",
            group.code if group else "",
            s.sample_type, s.tissue, s.laterality, s.preservation,
            s.protocol_set, s.destination, int(s.required), int(s.collected),
            s.collected_on, s.collected_by, s.not_collected_reason,
            s.container_label, s.cassette_number, s.freezer, s.box, s.position,
            s.shipped_on, s.shipped_to, s.notes,
        ])
    return csv_response("samples.csv", header, rows)
