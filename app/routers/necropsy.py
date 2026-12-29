"""Necropsy: worklist, the bench form, gross findings, samples and photos."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile

from ..auth import current_user, log, require_edit
from ..config import PHOTO_DIR
from ..database import get_db
from ..helpers import (
    csv_response,
    form_bool,
    form_date,
    form_float,
    form_int,
    form_str,
    paginate,
    render,
)
from ..models import (
    Animal,
    Block,
    GrossFinding,
    Necropsy,
    OrganExam,
    Photo,
    Sample,
    User,
)
from ..protocol import (
    AUTOLYSIS_GRADES,
    BODY_CONDITION_SCORES,
    CASSETTE_BUDGET_NOTE,
    CONDITIONAL_SAMPLES,
    EUTHANASIA_METHODS,
    GROSS_FINDING_TERMS,
    LATERALITY,
    NECROPSY_STATUSES,
    PRESERVATION_METHODS,
    SAMPLE_DESTINATIONS,
    SAMPLE_TYPES,
    STANDARD_BLOCKS,
    organ_checklist_for,
    sample_template,
)

router = APIRouter(prefix="/necropsy")

PER_PAGE = 50
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/tiff": ".tif",
}
MAX_PHOTO_BYTES = 25 * 1024 * 1024


# --------------------------------------------------------------------------
# Worklist
# --------------------------------------------------------------------------


@router.get("")
def worklist(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    params = request.query_params
    status = params.get("status") or ""
    search = (params.get("q") or "").strip()

    stmt = select(Necropsy).join(Animal, Animal.id == Necropsy.animal_id)
    filters = []
    if status in NECROPSY_STATUSES:
        filters.append(Necropsy.status == status)
    if search:
        like = f"%{search}%"
        conditions = [Necropsy.prosector.ilike(like), Animal.cage_card.ilike(like)]
        if search.isdigit():
            conditions.append(Animal.mouse_id == int(search))
        filters.append(or_(*conditions))
    if filters:
        stmt = stmt.where(*filters)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pager = paginate(total, int(params.get("page") or 1), PER_PAGE)

    necropsies = db.scalars(
        stmt.options(selectinload(Necropsy.animal).selectinload(Animal.group))
        .order_by(Necropsy.necropsy_date.desc().nulls_last(), Necropsy.id.desc())
        .offset(pager["offset"])
        .limit(PER_PAGE)
    ).all()

    awaiting = db.scalars(
        select(Animal)
        .options(selectinload(Animal.group))
        .outerjoin(Necropsy, Necropsy.animal_id == Animal.id)
        .where(Animal.status.in_(("dead", "euthanized")), Necropsy.id.is_(None))
        .order_by(Animal.death_date.desc().nulls_last())
        .limit(25)
    ).all()

    counts = dict(
        db.execute(select(Necropsy.status, func.count()).group_by(Necropsy.status)).all()
    )

    # Heads placed in Formical-4 need to come out after 48 hours.
    decal_cutoff = date.today() - timedelta(days=2)
    decal_due = db.scalars(
        select(Necropsy)
        .options(selectinload(Necropsy.animal))
        .where(
            Necropsy.head_in_formical.is_(True),
            Necropsy.head_decal_end.is_(None),
            Necropsy.head_decal_start.is_not(None),
            Necropsy.head_decal_start <= decal_cutoff,
        )
        .order_by(Necropsy.head_decal_start)
        .limit(25)
    ).all()

    return render(
        request,
        "necropsy/worklist.html",
        {
            "necropsies": necropsies,
            "awaiting": awaiting,
            "counts": counts,
            "pager": pager,
            "params": params,
            "statuses": NECROPSY_STATUSES,
            "decal_due": decal_due,
        },
    )


@router.post("/start")
async def start_necropsy(
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    animal_id = form_int(form, "animal_id")
    animal = db.get(Animal, animal_id) if animal_id else None
    if animal is None:
        return RedirectResponse("/necropsy?err=Choose+an+animal.", status_code=303)

    existing = db.scalar(select(Necropsy).where(Necropsy.animal_id == animal.id))
    if existing is not None:
        return RedirectResponse(f"/necropsy/{animal.id}", status_code=303)

    necropsy = Necropsy(
        animal_id=animal.id,
        necropsy_date=animal.death_date or date.today(),
        prosector=user.display_name,
        created_by=user.username,
    )
    db.add(necropsy)
    db.flush()
    ensure_organ_exams(db, necropsy, animal)
    generate_samples(db, necropsy, animal)
    log(db, user, "create", "necropsy", necropsy.id, f"started necropsy for mouse {animal.label}")
    db.commit()
    return RedirectResponse(f"/necropsy/{animal.id}?msg=Necropsy+started.", status_code=303)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def ensure_organ_exams(db: Session, necropsy: Necropsy, animal: Animal) -> None:
    existing = {
        organ
        for (organ,) in db.execute(
            select(OrganExam.organ).where(OrganExam.necropsy_id == necropsy.id)
        ).all()
    }
    order = 0
    for system, organ in organ_checklist_for(animal.sex):
        order += 10
        if organ in existing:
            continue
        db.add(
            OrganExam(
                necropsy_id=necropsy.id,
                organ_system=system,
                organ=organ,
                sort_order=order,
            )
        )
    db.flush()


def generate_samples(db: Session, necropsy: Necropsy, animal: Animal) -> int:
    """Create the required sample rows for this animal, skipping duplicates."""
    existing = {
        (tissue, stype)
        for tissue, stype in db.execute(
            select(Sample.tissue, Sample.sample_type).where(
                Sample.necropsy_id == necropsy.id
            )
        ).all()
    }
    added = 0
    rows = sample_template(
        animal.sex,
        satellite=animal.biobank_satellite,
        cardiovascular=animal.echo_subset,
    )
    for row in rows:
        key = (row["tissue"], row["sample_type"])
        if key in existing:
            continue
        db.add(
            Sample(
                animal_id=animal.id,
                necropsy_id=necropsy.id,
                **row,
            )
        )
        existing.add(key)
        added += 1
    db.flush()
    return added


def _recount_cassettes(db: Session, necropsy: Necropsy) -> None:
    # The session runs with autoflush off, so pending changes to
    # Sample.collected must be flushed before this count is run or it reads
    # the pre-save state.
    db.flush()
    count = db.scalar(
        select(func.count())
        .select_from(Sample)
        .where(
            Sample.necropsy_id == necropsy.id,
            Sample.sample_type == "FFPE cassette",
            Sample.collected.is_(True),
        )
    ) or 0
    necropsy.cassette_count = count


# --------------------------------------------------------------------------
# The bench form
# --------------------------------------------------------------------------


@router.get("/worksheet/blank")
def blank_worksheet(
    request: Request,
    sex: str = "Female",
    satellite: int = 0,
    user: User = Depends(current_user),
):
    """A worksheet with no animal filled in, for stocking the necropsy room."""
    sex = sex if sex in ("Male", "Female") else "Female"
    return _render_worksheet(request, None, sex, bool(satellite), False)


def _render_worksheet(
    request: Request,
    animal: Animal | None,
    sex: str,
    satellite: bool,
    cardiovascular: bool,
):
    groups: dict[str, list[str]] = {}
    for system, organ in organ_checklist_for(sex):
        groups.setdefault(system, []).append(organ)

    rows = sample_template(sex, satellite=satellite, cardiovascular=cardiovascular)
    sample_groups: dict[str, list[dict]] = {}
    for row in rows:
        # Jinja resolves s.tissue on a plain dict, so no wrapper object needed.
        sample_groups.setdefault(row["protocol_set"], []).append(
            {"tissue": row["tissue"], "preservation": row["preservation"]}
        )

    return render(
        request,
        "necropsy/worksheet.html",
        {
            "animal": animal,
            "sex": sex,
            "organ_groups": groups,
            "sample_groups": sample_groups,
            "conditional_samples": CONDITIONAL_SAMPLES,
            "cassette_note": CASSETTE_BUDGET_NOTE,
        },
    )


@router.get("/{animal_id}/worksheet")
def animal_worksheet(
    animal_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """A worksheet for one animal, with its identity and protocol set filled in."""
    animal = db.get(Animal, animal_id)
    if animal is None:
        return render(
            request, "error.html", {"code": 404, "message": "No such animal."}, 404
        )
    return _render_worksheet(
        request, animal, animal.sex, animal.biobank_satellite, animal.echo_subset
    )


@router.get("/{animal_id}")
def necropsy_page(
    animal_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    animal = db.get(Animal, animal_id)
    if animal is None:
        return render(request, "error.html", {"code": 404, "message": "No such animal."}, 404)

    necropsy = db.scalar(
        select(Necropsy)
        .options(
            selectinload(Necropsy.organ_exams),
            selectinload(Necropsy.gross_findings),
            selectinload(Necropsy.samples),
            selectinload(Necropsy.photos),
        )
        .where(Necropsy.animal_id == animal_id)
    )
    if necropsy is None:
        return render(
            request,
            "necropsy/not_started.html",
            {"animal": animal},
        )

    organ_exams = sorted(necropsy.organ_exams, key=lambda o: (o.sort_order, o.organ))
    grouped: dict[str, list[OrganExam]] = {}
    for exam in organ_exams:
        grouped.setdefault(exam.organ_system, []).append(exam)

    samples = sorted(necropsy.samples, key=lambda s: (s.sort_order, s.id))
    sample_groups: dict[str, list[Sample]] = {}
    for sample in samples:
        sample_groups.setdefault(sample.protocol_set, []).append(sample)

    organs = [organ for _, organ in organ_checklist_for(animal.sex)]

    return render(
        request,
        "necropsy/form.html",
        {
            "animal": animal,
            "necropsy": necropsy,
            "organ_groups": grouped,
            "sample_groups": sample_groups,
            "organs": organs,
            "findings": sorted(necropsy.gross_findings, key=lambda f: f.id),
            "photos": sorted(necropsy.photos, key=lambda p: p.id),
            "body_condition_scores": BODY_CONDITION_SCORES,
            "autolysis_grades": AUTOLYSIS_GRADES,
            "euthanasia_methods": EUTHANASIA_METHODS,
            "finding_terms": GROSS_FINDING_TERMS,
            "laterality": LATERALITY,
            "statuses": NECROPSY_STATUSES,
            "sample_types": SAMPLE_TYPES,
            "preservation_methods": PRESERVATION_METHODS,
            "destinations": SAMPLE_DESTINATIONS,
            "conditional_samples": CONDITIONAL_SAMPLES,
            "cassette_note": CASSETTE_BUDGET_NOTE,
        },
    )


@router.post("/{necropsy_id}/save")
async def save_necropsy(
    necropsy_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)
    animal = db.get(Animal, necropsy.animal_id)

    necropsy.necropsy_date = form_date(form, "necropsy_date")
    necropsy.prosector = form_str(form, "prosector")
    necropsy.euthanasia_method = form_str(form, "euthanasia_method")
    necropsy.time_found_or_euthanized = form_str(form, "time_found_or_euthanized")
    necropsy.time_necropsy_start = form_str(form, "time_necropsy_start")
    necropsy.body_weight_g = form_float(form, "body_weight_g")
    necropsy.body_condition_score = form_int(form, "body_condition_score")
    necropsy.autolysis = form_str(form, "autolysis") or "none"
    necropsy.external_exam_normal = form_bool(form, "external_exam_normal")
    necropsy.external_findings = form_str(form, "external_findings")
    necropsy.tail_snip_taken = form_bool(form, "tail_snip_taken")
    necropsy.blood_smear_made = form_bool(form, "blood_smear_made")
    necropsy.suspect_lymphoma_leukemia = form_bool(form, "suspect_lymphoma_leukemia")
    necropsy.lungs_infused = form_bool(form, "lungs_infused")
    necropsy.gi_infused = form_bool(form, "gi_infused")
    necropsy.head_in_formical = form_bool(form, "head_in_formical")
    necropsy.head_decal_start = form_date(form, "head_decal_start")
    necropsy.head_decal_end = form_date(form, "head_decal_end")
    necropsy.brain_sectioned = form_bool(form, "brain_sectioned")
    necropsy.carcass_disposition = form_str(form, "carcass_disposition")
    # The heart panel is only rendered for animals in the echo subset. Writing
    # these unconditionally would erase recorded weights if an animal were
    # later taken out of that subset.
    if "heart_weight_mg" in form:
        necropsy.heart_weight_mg = form_float(form, "heart_weight_mg")
        necropsy.lv_mass_mg = form_float(form, "lv_mass_mg")
        necropsy.rv_mass_mg = form_float(form, "rv_mass_mg")
        necropsy.heart_sections_collected = form_bool(form, "heart_sections_collected")
    necropsy.gross_summary = form_str(form, "gross_summary")
    necropsy.notes = form_str(form, "notes")
    necropsy.trimmed_on = form_date(form, "trimmed_on")
    necropsy.submitted_on = form_date(form, "submitted_on")

    if necropsy.head_in_formical and not necropsy.head_decal_start:
        necropsy.head_decal_start = necropsy.necropsy_date or date.today()

    # Organ checklist. A ticked box means abnormal; everything else on the
    # list is recorded as examined and grossly normal, which is what the SOP
    # requires of every mouse. Anything else goes in the note.
    for exam in db.scalars(
        select(OrganExam).where(OrganExam.necropsy_id == necropsy.id)
    ).all():
        abnormal = form_bool(form, f"organ_{exam.id}_abnormal")
        exam.result = "abnormal" if abnormal else "normal"
        exam.examined = True
        exam.note = form_str(form, f"organ_{exam.id}_note")

    new_status = form_str(form, "status")
    if new_status in NECROPSY_STATUSES:
        was = necropsy.status
        necropsy.status = new_status
        if new_status != "in progress" and was == "in progress":
            necropsy.completed_at = datetime.now(timezone.utc)

    _recount_cassettes(db, necropsy)
    log(
        db,
        user,
        "update",
        "necropsy",
        necropsy.id,
        f"saved necropsy for mouse {animal.label if animal else necropsy.animal_id}",
    )
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg=Necropsy+saved.#top", status_code=303
    )


# --------------------------------------------------------------------------
# Gross findings
# --------------------------------------------------------------------------


@router.post("/{necropsy_id}/findings/add")
async def add_finding(
    necropsy_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)

    organ = form_str(form, "organ")
    finding_term = form_str(form, "finding")
    if not organ and not finding_term:
        return RedirectResponse(
            f"/necropsy/{necropsy.animal_id}?err=Give+at+least+an+organ+or+a+finding.#findings",
            status_code=303,
        )

    system = ""
    for sys_name, organ_name in organ_checklist_for(
        db.get(Animal, necropsy.animal_id).sex
    ):
        if organ_name == organ:
            system = sys_name
            break

    finding = GrossFinding(
        necropsy_id=necropsy.id,
        organ_system=system,
        organ=organ,
        finding=finding_term,
        laterality=form_str(form, "laterality"),
        location_detail=form_str(form, "location_detail"),
        length_mm=form_float(form, "length_mm"),
        width_mm=form_float(form, "width_mm"),
        height_mm=form_float(form, "height_mm"),
        count=form_int(form, "count"),
        color=form_str(form, "color"),
        consistency=form_str(form, "consistency"),
        suspect_neoplasm=form_bool(form, "suspect_neoplasm"),
        photographed=form_bool(form, "photographed"),
        description=form_str(form, "description"),
    )
    db.add(finding)

    # Mark the matching organ abnormal so the checklist and the findings agree.
    if organ:
        exam = db.scalar(
            select(OrganExam).where(
                OrganExam.necropsy_id == necropsy.id, OrganExam.organ == organ
            )
        )
        if exam is not None:
            exam.result = "abnormal"
            exam.examined = True

    db.flush()
    log(db, user, "create", "gross_finding", finding.id, f"{organ}: {finding_term}")
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg=Finding+added.#findings", status_code=303
    )


@router.post("/findings/{finding_id}/delete")
def delete_finding(
    finding_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    finding = db.get(GrossFinding, finding_id)
    if finding is None:
        return RedirectResponse("/necropsy?err=No+such+finding.", status_code=303)
    necropsy = db.get(Necropsy, finding.necropsy_id)
    animal_id = necropsy.animal_id if necropsy else None
    log(db, user, "delete", "gross_finding", finding_id, f"{finding.organ}: {finding.finding}")
    db.delete(finding)
    db.commit()
    return RedirectResponse(
        f"/necropsy/{animal_id}?msg=Finding+removed.#findings", status_code=303
    )


# --------------------------------------------------------------------------
# Samples on the bench form
# --------------------------------------------------------------------------


@router.post("/{necropsy_id}/samples/save")
async def save_samples(
    necropsy_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)

    today = date.today()
    changed = 0
    for sample in db.scalars(
        select(Sample).where(Sample.necropsy_id == necropsy.id)
    ).all():
        collected = form_bool(form, f"sample_{sample.id}_collected")
        if collected != sample.collected:
            changed += 1
            sample.collected = collected
            if collected:
                sample.collected_on = necropsy.necropsy_date or today
                sample.collected_by = user.display_name
            else:
                sample.collected_on = None
                sample.collected_by = ""
        sample.cassette_number = form_str(form, f"sample_{sample.id}_cassette")
        sample.container_label = form_str(form, f"sample_{sample.id}_label")
        sample.not_collected_reason = form_str(form, f"sample_{sample.id}_reason")

    _recount_cassettes(db, necropsy)
    log(db, user, "update", "necropsy_samples", necropsy.id, f"{changed} sample(s) changed")
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg=Sample+checklist+saved.#samples",
        status_code=303,
    )


@router.post("/{necropsy_id}/organs/rebuild")
def rebuild_organ_checklist(
    necropsy_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    """Add any organ rows missing from the checklist, leaving results intact."""
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)
    animal = db.get(Animal, necropsy.animal_id)
    before = db.scalar(
        select(func.count()).select_from(OrganExam).where(
            OrganExam.necropsy_id == necropsy.id
        )
    ) or 0
    ensure_organ_exams(db, necropsy, animal)
    after = db.scalar(
        select(func.count()).select_from(OrganExam).where(
            OrganExam.necropsy_id == necropsy.id
        )
    ) or 0
    log(db, user, "update", "necropsy_organs", necropsy.id, f"added {after - before} organ(s)")
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg={after - before}+organ+row(s)+added.#organs",
        status_code=303,
    )


@router.post("/{necropsy_id}/samples/regenerate")
def regenerate_samples(
    necropsy_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)
    animal = db.get(Animal, necropsy.animal_id)
    added = generate_samples(db, necropsy, animal)
    log(db, user, "update", "necropsy_samples", necropsy.id, f"added {added} protocol sample(s)")
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg={added}+protocol+sample(s)+added.#samples",
        status_code=303,
    )


@router.post("/{necropsy_id}/samples/conditional")
async def add_conditional_samples(
    necropsy_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)

    trigger = form_str(form, "trigger")
    block = next((c for c in CONDITIONAL_SAMPLES if c["trigger"] == trigger), None)
    if block is None:
        return RedirectResponse(
            f"/necropsy/{necropsy.animal_id}?err=Unknown+trigger.#samples", status_code=303
        )

    max_order = db.scalar(
        select(func.max(Sample.sort_order)).where(Sample.necropsy_id == necropsy.id)
    ) or 0
    added = 0
    for row in block["samples"]:
        max_order += 10
        db.add(
            Sample(
                animal_id=necropsy.animal_id,
                necropsy_id=necropsy.id,
                protocol_set="lesion-driven",
                destination=row.get("destination", "local histopathology"),
                sort_order=max_order,
                **{k: v for k, v in row.items() if k != "destination"},
            )
        )
        added += 1
    log(db, user, "create", "necropsy_samples", necropsy.id, f"{trigger}: {added} sample(s)")
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg={added}+sample(s)+added+for+{trigger}.#samples",
        status_code=303,
    )


@router.post("/{necropsy_id}/samples/add")
async def add_sample(
    necropsy_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)

    tissue = form_str(form, "tissue")
    if not tissue:
        return RedirectResponse(
            f"/necropsy/{necropsy.animal_id}?err=Name+the+tissue.#samples", status_code=303
        )
    max_order = db.scalar(
        select(func.max(Sample.sort_order)).where(Sample.necropsy_id == necropsy.id)
    ) or 0
    sample = Sample(
        animal_id=necropsy.animal_id,
        necropsy_id=necropsy.id,
        sample_type=form_str(form, "sample_type") or "other",
        tissue=tissue,
        laterality=form_str(form, "laterality"),
        preservation=form_str(form, "preservation"),
        destination=form_str(form, "destination") or "local histopathology",
        protocol_set="ad hoc",
        required=False,
        notes=form_str(form, "notes"),
        sort_order=max_order + 10,
    )
    db.add(sample)
    db.flush()
    log(db, user, "create", "sample", sample.id, tissue)
    db.commit()
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?msg=Sample+added.#samples", status_code=303
    )


@router.post("/samples/{sample_id}/delete")
def delete_sample(
    sample_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    sample = db.get(Sample, sample_id)
    if sample is None:
        return RedirectResponse("/necropsy?err=No+such+sample.", status_code=303)
    animal_id = sample.animal_id
    if sample.required and sample.protocol_set in ("all mice", "satellite (Attachment B)"):
        return RedirectResponse(
            f"/necropsy/{animal_id}?err=This+is+a+required+protocol+sample.+"
            f"Mark+it+not+collected+with+a+reason+instead+of+deleting+it.#samples",
            status_code=303,
        )
    log(db, user, "delete", "sample", sample_id, sample.tissue)
    db.delete(sample)
    db.commit()
    return RedirectResponse(f"/necropsy/{animal_id}?msg=Sample+removed.#samples", status_code=303)


# --------------------------------------------------------------------------
# Blocks generated from the necropsy
# --------------------------------------------------------------------------


@router.post("/{necropsy_id}/blocks/generate")
def generate_blocks(
    necropsy_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)
    animal = db.get(Animal, necropsy.animal_id)

    existing = {
        code
        for (code,) in db.execute(
            select(Block.block_code).where(Block.animal_id == animal.id)
        ).all()
    }
    gonad = "ovary" if animal.sex == "Female" else "testis"
    added = 0
    for number, tissues, decalcified in STANDARD_BLOCKS:
        code = f"{animal.label}-{number}"
        if code in existing:
            continue
        db.add(
            Block(
                animal_id=animal.id,
                block_code=code,
                block_number=number,
                tissues=tissues.replace("gonad", gonad),
                block_set="BTSC standard",
                decalcified=decalcified,
                embedded_on=None,
            )
        )
        added += 1
    log(db, user, "create", "block", animal.id, f"generated {added} standard block(s)")
    db.commit()
    return RedirectResponse(
        f"/histopath/{animal.id}?msg={added}+standard+block(s)+created.", status_code=303
    )


# --------------------------------------------------------------------------
# Photographs
# --------------------------------------------------------------------------


def _safe_stem(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", text)[:60] or "photo"


@router.post("/{necropsy_id}/photos")
async def upload_photos(
    necropsy_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    necropsy = db.get(Necropsy, necropsy_id)
    if necropsy is None:
        return RedirectResponse("/necropsy?err=No+such+necropsy.", status_code=303)

    form = await request.form()
    caption = form_str(form, "caption")
    uploads = form.getlist("photos")
    saved = 0
    problems: list[str] = []

    for upload in uploads:
        if not isinstance(upload, UploadFile) or not upload.filename:
            continue
        content_type = (upload.content_type or "").lower()
        if content_type not in ALLOWED_IMAGE_TYPES:
            problems.append(f"{upload.filename}: not an accepted image type")
            continue
        data = await upload.read()
        if len(data) > MAX_PHOTO_BYTES:
            problems.append(f"{upload.filename}: larger than 25 MB")
            continue
        suffix = ALLOWED_IMAGE_TYPES[content_type]
        stored = f"{necropsy.animal_id}_{uuid.uuid4().hex[:12]}{suffix}"
        (PHOTO_DIR / stored).write_bytes(data)
        db.add(
            Photo(
                animal_id=necropsy.animal_id,
                necropsy_id=necropsy.id,
                filename=stored,
                original_name=_safe_stem(upload.filename),
                caption=caption,
                content_type=content_type,
                size_bytes=len(data),
                uploaded_by=user.username,
            )
        )
        saved += 1

    log(db, user, "create", "photo", necropsy.id, f"{saved} photo(s) uploaded")
    db.commit()

    message = f"msg={saved}+photo(s)+uploaded."
    if problems:
        message = "err=" + "+".join(_safe_stem(p) for p in problems[:3])
    return RedirectResponse(
        f"/necropsy/{necropsy.animal_id}?{message}#photos", status_code=303
    )


@router.post("/photos/{photo_id}/delete")
def delete_photo(
    photo_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    photo = db.get(Photo, photo_id)
    if photo is None:
        return RedirectResponse("/necropsy?err=No+such+photo.", status_code=303)
    animal_id = photo.animal_id
    path = PHOTO_DIR / photo.filename
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
    log(db, user, "delete", "photo", photo_id, photo.original_name)
    db.delete(photo)
    db.commit()
    return RedirectResponse(f"/necropsy/{animal_id}?msg=Photo+removed.#photos", status_code=303)


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


@router.get("/export/findings.csv")
def export_findings(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            Animal.mouse_id,
            Animal.sex,
            Necropsy.necropsy_date,
            GrossFinding.organ_system,
            GrossFinding.organ,
            GrossFinding.finding,
            GrossFinding.laterality,
            GrossFinding.length_mm,
            GrossFinding.width_mm,
            GrossFinding.height_mm,
            GrossFinding.count,
            GrossFinding.color,
            GrossFinding.consistency,
            GrossFinding.suspect_neoplasm,
            GrossFinding.description,
        )
        .join(Necropsy, Necropsy.id == GrossFinding.necropsy_id)
        .join(Animal, Animal.id == Necropsy.animal_id)
        .order_by(Animal.mouse_id, GrossFinding.id)
    ).all()
    header = [
        "mouse_id", "sex", "necropsy_date", "organ_system", "organ", "finding",
        "laterality", "length_mm", "width_mm", "height_mm", "count", "color",
        "consistency", "suspect_neoplasm", "description",
    ]
    return csv_response("gross_findings.csv", header, rows)
