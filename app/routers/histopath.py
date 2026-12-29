"""Histopathology: blocks, slides, diagnoses, IHC and tissue microarrays."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_user, log, require_edit, require_pathologist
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
    Diagnosis,
    HistopathFinding,
    IHCResult,
    LungMetastasisCheck,
    Necropsy,
    RadiationGroup,
    Slide,
    TMA,
    TMACore,
    User,
)
from ..protocol import (
    ALL_ORGANS,
    DISTRIBUTION_TERMS,
    IHC_MARKERS,
    IHC_RESULTS,
    LATERALITY,
    MALIGNANCY_TERMS,
    ORGAN_SYSTEMS,
    SEVERITY_GRADES,
    SLIDE_STAINS,
    TUMOR_CLASSES,
    histopath_organs_for,
)

router = APIRouter(prefix="/histopath")

PER_PAGE = 50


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
    view = params.get("view") or "pending"
    search = (params.get("q") or "").strip()

    diagnosed = select(HistopathFinding.animal_id).distinct()

    stmt = (
        select(Animal)
        .join(Necropsy, Necropsy.animal_id == Animal.id)
        .options(selectinload(Animal.group), selectinload(Animal.necropsy))
    )
    if view == "pending":
        stmt = stmt.where(
            Necropsy.status.in_(("complete", "trimmed", "submitted")),
            Animal.id.not_in(diagnosed),
        )
    elif view == "diagnosed":
        stmt = stmt.where(Animal.id.in_(diagnosed))
    if search:
        like = f"%{search}%"
        conditions = [Animal.cage_card.ilike(like)]
        if search.isdigit():
            conditions.append(Animal.mouse_id == int(search))
        stmt = stmt.where(or_(*conditions))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pager = paginate(total, int(params.get("page") or 1), PER_PAGE)

    animals = db.scalars(
        stmt.order_by(Necropsy.necropsy_date.desc().nulls_last(), Animal.mouse_id)
        .offset(pager["offset"])
        .limit(PER_PAGE)
    ).all()

    counts = {
        "pending": db.scalar(
            select(func.count())
            .select_from(Animal)
            .join(Necropsy, Necropsy.animal_id == Animal.id)
            .where(
                Necropsy.status.in_(("complete", "trimmed", "submitted")),
                Animal.id.not_in(diagnosed),
            )
        ) or 0,
        "diagnosed": db.scalar(
            select(func.count(func.distinct(HistopathFinding.animal_id)))
        ) or 0,
        "blocks": db.scalar(select(func.count()).select_from(Block)) or 0,
        "slides": db.scalar(select(func.count()).select_from(Slide)) or 0,
    }

    return render(
        request,
        "histopath/worklist.html",
        {
            "animals": animals,
            "pager": pager,
            "params": params,
            "view": view,
            "counts": counts,
        },
    )


# --------------------------------------------------------------------------
# One case
# --------------------------------------------------------------------------


@router.get("/diagnoses")
def diagnosis_list(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    params = request.query_params
    stmt = select(Diagnosis)
    search = (params.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(Diagnosis.term.ilike(like), Diagnosis.organ.ilike(like),
                Diagnosis.synonyms.ilike(like))
        )
    category = params.get("category")
    if category in ("neoplastic", "non-neoplastic"):
        stmt = stmt.where(Diagnosis.category == category)
    if params.get("inactive") != "1":
        stmt = stmt.where(Diagnosis.is_active.is_(True))

    diagnoses = db.scalars(
        stmt.order_by(Diagnosis.organ_system, Diagnosis.organ, Diagnosis.term)
    ).all()

    usage = dict(
        db.execute(
            select(HistopathFinding.diagnosis_id, func.count()).group_by(
                HistopathFinding.diagnosis_id
            )
        ).all()
    )

    return render(
        request,
        "histopath/diagnoses.html",
        {
            "diagnoses": diagnoses,
            "params": params,
            "usage": usage,
            "organ_systems": ORGAN_SYSTEMS,
            "all_organs": ALL_ORGANS,
            "malignancy_terms": MALIGNANCY_TERMS,
            "tumor_classes": TUMOR_CLASSES,
        },
    )


@router.post("/diagnoses/add")
async def add_diagnosis(
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    term = form_str(form, "term")
    organ = form_str(form, "organ")
    if not term:
        return RedirectResponse("/histopath/diagnoses?err=Give+a+term.", status_code=303)

    clash = db.scalar(
        select(Diagnosis).where(Diagnosis.term == term, Diagnosis.organ == organ)
    )
    if clash is not None:
        if not clash.is_active:
            clash.is_active = True
            db.commit()
            return RedirectResponse(
                "/histopath/diagnoses?msg=That+term+already+existed+and+has+been+"
                "reactivated.",
                status_code=303,
            )
        return RedirectResponse(
            "/histopath/diagnoses?err=That+term+already+exists+for+that+organ.",
            status_code=303,
        )

    category = form_str(form, "category") or "neoplastic"
    diagnosis = Diagnosis(
        term=term,
        organ=organ,
        organ_system=form_str(form, "organ_system"),
        category=category,
        malignancy=form_str(form, "malignancy")
        or ("malignant" if category == "neoplastic" else "not applicable"),
        tumor_class=form_str(form, "tumor_class")
        or ("solid" if category == "neoplastic" else "not applicable"),
        synonyms=form_str(form, "synonyms"),
        notes=form_str(form, "notes"),
    )
    db.add(diagnosis)
    db.flush()
    log(db, user, "create", "diagnosis", diagnosis.id, diagnosis.display)
    db.commit()
    return RedirectResponse("/histopath/diagnoses?msg=Term+added.", status_code=303)


@router.post("/diagnoses/{diagnosis_id}/update")
async def update_diagnosis(
    diagnosis_id: int,
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    diagnosis = db.get(Diagnosis, diagnosis_id)
    if diagnosis is None:
        return RedirectResponse("/histopath/diagnoses?err=No+such+term.", status_code=303)

    if form_str(form, "action") == "toggle":
        diagnosis.is_active = not diagnosis.is_active
        log(
            db, user, "update", "diagnosis", diagnosis.id,
            f"{'activated' if diagnosis.is_active else 'retired'} {diagnosis.display}",
        )
        db.commit()
        state = "reactivated" if diagnosis.is_active else "retired"
        return RedirectResponse(f"/histopath/diagnoses?msg=Term+{state}.", status_code=303)

    diagnosis.term = form_str(form, "term") or diagnosis.term
    diagnosis.organ = form_str(form, "organ")
    diagnosis.organ_system = form_str(form, "organ_system")
    diagnosis.category = form_str(form, "category") or diagnosis.category
    diagnosis.malignancy = form_str(form, "malignancy") or diagnosis.malignancy
    diagnosis.tumor_class = form_str(form, "tumor_class") or diagnosis.tumor_class
    diagnosis.synonyms = form_str(form, "synonyms")
    diagnosis.notes = form_str(form, "notes")
    log(db, user, "update", "diagnosis", diagnosis.id, diagnosis.display)
    db.commit()
    return RedirectResponse("/histopath/diagnoses?msg=Term+updated.", status_code=303)


@router.get("/tma")
def tma_list(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    tmas = db.scalars(
        select(TMA).options(selectinload(TMA.cores)).order_by(TMA.name)
    ).all()
    candidates = db.scalars(
        select(Animal)
        .join(HistopathFinding, HistopathFinding.animal_id == Animal.id)
        .where(
            HistopathFinding.tumor_class.in_(("round cell", "leukemia/lymphoma"))
        )
        .distinct()
        .order_by(Animal.mouse_id)
        .limit(200)
    ).all()
    return render(
        request,
        "histopath/tma.html",
        {"tmas": tmas, "candidates": candidates, "markers": IHC_MARKERS},
    )


@router.post("/tma/add")
async def add_tma(
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    name = form_str(form, "name")
    if not name:
        return RedirectResponse("/histopath/tma?err=Give+the+array+a+name.", status_code=303)
    if db.scalar(select(TMA).where(TMA.name == name)):
        return RedirectResponse("/histopath/tma?err=That+name+is+taken.", status_code=303)
    tma = TMA(
        name=name,
        description=form_str(form, "description"),
        rows=form_int(form, "rows"),
        columns=form_int(form, "columns"),
        constructed_on=form_date(form, "constructed_on"),
    )
    db.add(tma)
    db.flush()
    log(db, user, "create", "tma", tma.id, name)
    db.commit()
    return RedirectResponse("/histopath/tma?msg=Array+created.", status_code=303)


@router.post("/tma/{tma_id}/cores/add")
async def add_tma_core(
    tma_id: int,
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    tma = db.get(TMA, tma_id)
    if tma is None:
        return RedirectResponse("/histopath/tma?err=No+such+array.", status_code=303)
    position = form_str(form, "core_position")
    if not position:
        return RedirectResponse("/histopath/tma?err=Give+a+core+position.", status_code=303)
    if db.scalar(
        select(TMACore).where(TMACore.tma_id == tma_id, TMACore.core_position == position)
    ):
        return RedirectResponse(
            f"/histopath/tma?err=Position+{position}+is+already+used.", status_code=303
        )
    core = TMACore(
        tma_id=tma_id,
        animal_id=form_int(form, "animal_id"),
        block_id=form_int(form, "block_id"),
        core_position=position,
        tissue=form_str(form, "tissue"),
        notes=form_str(form, "notes"),
    )
    db.add(core)
    db.commit()
    return RedirectResponse("/histopath/tma?msg=Core+added.", status_code=303)


@router.get("/{animal_id}")
def case_page(
    animal_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    animal = db.get(Animal, animal_id)
    if animal is None:
        return render(request, "error.html", {"code": 404, "message": "No such animal."}, 404)

    blocks = db.scalars(
        select(Block)
        .options(selectinload(Block.slides))
        .where(Block.animal_id == animal_id)
        .order_by(Block.block_number.nulls_last(), Block.block_code)
    ).all()
    findings = db.scalars(
        select(HistopathFinding)
        .options(selectinload(HistopathFinding.diagnosis), selectinload(HistopathFinding.block))
        .where(HistopathFinding.animal_id == animal_id)
        .order_by(HistopathFinding.id)
    ).all()
    ihc = db.scalars(
        select(IHCResult).where(IHCResult.animal_id == animal_id).order_by(IHCResult.marker)
    ).all()
    lung_check = db.scalar(
        select(LungMetastasisCheck).where(LungMetastasisCheck.animal_id == animal_id)
    )

    diagnoses = db.scalars(
        select(Diagnosis)
        .where(Diagnosis.is_active.is_(True))
        .order_by(Diagnosis.organ_system, Diagnosis.organ, Diagnosis.term)
    ).all()

    has_solid_tumor = any(f.tumor_class == "solid" and f.category == "neoplastic" for f in findings)
    has_round_cell = any(
        f.tumor_class in ("round cell", "leukemia/lymphoma") for f in findings
    )

    return render(
        request,
        "histopath/case.html",
        {
            "animal": animal,
            "blocks": blocks,
            "findings": findings,
            "ihc": {i.marker: i for i in ihc},
            "lung_check": lung_check,
            "diagnoses": diagnoses,
            "all_organs": histopath_organs_for(animal.sex),
            "severity_grades": SEVERITY_GRADES,
            "distribution_terms": DISTRIBUTION_TERMS,
            "malignancy_terms": MALIGNANCY_TERMS,
            "tumor_classes": TUMOR_CLASSES,
            "laterality": LATERALITY,
            "slide_stains": SLIDE_STAINS,
            "ihc_markers": IHC_MARKERS,
            "ihc_results": IHC_RESULTS,
            "has_solid_tumor": has_solid_tumor,
            "has_round_cell": has_round_cell,
        },
    )


@router.post("/{animal_id}/blocks/add")
async def add_block(
    animal_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    animal = db.get(Animal, animal_id)
    if animal is None:
        return RedirectResponse("/histopath?err=No+such+animal.", status_code=303)

    code = form_str(form, "block_code")
    if not code:
        number = form_int(form, "block_number")
        if number is None:
            highest = db.scalar(
                select(func.max(Block.block_number)).where(Block.animal_id == animal_id)
            ) or 0
            number = highest + 1
        code = f"{animal.label}-{number}"
    else:
        number = form_int(form, "block_number")

    if db.scalar(select(Block).where(Block.animal_id == animal_id, Block.block_code == code)):
        return RedirectResponse(
            f"/histopath/{animal_id}?err=Block+{code}+already+exists.#blocks", status_code=303
        )

    block = Block(
        animal_id=animal_id,
        block_code=code,
        block_number=number,
        tissues=form_str(form, "tissues"),
        block_set=form_str(form, "block_set") or "lesion",
        decalcified=form_bool(form, "decalcified"),
        embedded_on=form_date(form, "embedded_on"),
        storage_location=form_str(form, "storage_location"),
        notes=form_str(form, "notes"),
    )
    db.add(block)
    db.flush()
    log(db, user, "create", "block", block.id, code)
    db.commit()
    return RedirectResponse(f"/histopath/{animal_id}?msg=Block+added.#blocks", status_code=303)


@router.post("/blocks/{block_id}/delete")
def delete_block(
    block_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    block = db.get(Block, block_id)
    if block is None:
        return RedirectResponse("/histopath?err=No+such+block.", status_code=303)
    animal_id = block.animal_id
    used = db.scalar(
        select(func.count()).select_from(HistopathFinding).where(
            HistopathFinding.block_id == block_id
        )
    ) or 0
    if used:
        return RedirectResponse(
            f"/histopath/{animal_id}?err=That+block+has+{used}+diagnosis(es)+"
            f"attached.+Remove+them+first.#blocks",
            status_code=303,
        )
    ihc_used = db.scalar(
        select(func.count()).select_from(IHCResult).where(IHCResult.block_id == block_id)
    ) or 0
    core_used = db.scalar(
        select(func.count()).select_from(TMACore).where(TMACore.block_id == block_id)
    ) or 0
    if ihc_used or core_used:
        return RedirectResponse(
            f"/histopath/{animal_id}?err=That+block+is+referenced+by+{ihc_used}+IHC+"
            f"result(s)+and+{core_used}+TMA+core(s).+Remove+those+first.#blocks",
            status_code=303,
        )
    log(db, user, "delete", "block", block_id, block.block_code)
    db.delete(block)
    db.commit()
    return RedirectResponse(f"/histopath/{animal_id}?msg=Block+removed.#blocks", status_code=303)


@router.post("/blocks/{block_id}/slides/add")
async def add_slide(
    block_id: int,
    request: Request,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    form = await request.form()
    block = db.get(Block, block_id)
    if block is None:
        return RedirectResponse("/histopath?err=No+such+block.", status_code=303)

    stain = form_str(form, "stain") or "H&E"
    count = db.scalar(
        select(func.count()).select_from(Slide).where(Slide.block_id == block_id)
    ) or 0
    code = form_str(form, "slide_code") or f"{block.block_code}-{count + 1}"

    slide = Slide(
        block_id=block_id,
        slide_code=code,
        stain=stain,
        section_number=form_int(form, "section_number"),
        cut_on=form_date(form, "cut_on") or date.today(),
        notes=form_str(form, "notes"),
    )
    db.add(slide)
    db.flush()
    log(db, user, "create", "slide", slide.id, f"{code} ({stain})")
    db.commit()
    return RedirectResponse(
        f"/histopath/{block.animal_id}?msg=Slide+added.#blocks", status_code=303
    )


@router.post("/slides/{slide_id}/delete")
def delete_slide(
    slide_id: int,
    user: User = Depends(require_edit),
    db: Session = Depends(get_db),
):
    slide = db.get(Slide, slide_id)
    if slide is None:
        return RedirectResponse("/histopath?err=No+such+slide.", status_code=303)
    block = db.get(Block, slide.block_id)
    animal_id = block.animal_id if block else None
    log(db, user, "delete", "slide", slide_id, slide.slide_code)
    db.delete(slide)
    db.commit()
    return RedirectResponse(f"/histopath/{animal_id}?msg=Slide+removed.#blocks", status_code=303)


@router.post("/{animal_id}/findings/add")
async def add_finding(
    animal_id: int,
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    animal = db.get(Animal, animal_id)
    if animal is None:
        return RedirectResponse("/histopath?err=No+such+animal.", status_code=303)

    diagnosis_id = form_int(form, "diagnosis_id")
    free_text = form_str(form, "diagnosis_text")
    if diagnosis_id is None and not free_text:
        return RedirectResponse(
            f"/histopath/{animal_id}?err=Choose+a+term+or+type+one.#findings",
            status_code=303,
        )

    diagnosis = db.get(Diagnosis, diagnosis_id) if diagnosis_id else None
    category = form_str(form, "category") or (
        diagnosis.category if diagnosis else "neoplastic"
    )
    malignancy = form_str(form, "malignancy") or (
        diagnosis.malignancy if diagnosis else ""
    )
    tumor_class = form_str(form, "tumor_class") or (
        diagnosis.tumor_class if diagnosis else ""
    )
    organ = form_str(form, "organ") or (diagnosis.organ if diagnosis else "")

    finding = HistopathFinding(
        animal_id=animal_id,
        block_id=form_int(form, "block_id"),
        slide_id=form_int(form, "slide_id"),
        diagnosis_id=diagnosis.id if diagnosis else None,
        organ=organ,
        diagnosis_text=free_text,
        category=category,
        malignancy=malignancy,
        tumor_class=tumor_class,
        severity=form_str(form, "severity"),
        distribution=form_str(form, "distribution"),
        laterality=form_str(form, "laterality"),
        is_primary_tumor=form_bool(form, "is_primary_tumor"),
        is_metastasis=form_bool(form, "is_metastasis"),
        metastasis_source_id=form_int(form, "metastasis_source_id"),
        is_cause_of_death=form_bool(form, "is_cause_of_death"),
        micrometastasis=form_bool(form, "micrometastasis"),
        comment=form_str(form, "comment"),
        diagnosed_by=user.display_name,
        diagnosed_on=form_date(form, "diagnosed_on") or date.today(),
    )
    db.add(finding)
    db.flush()
    log(db, user, "create", "histopath_finding", finding.id,
        f"mouse {animal.label}: {finding.display_term}")
    db.commit()
    return RedirectResponse(
        f"/histopath/{animal_id}?msg=Diagnosis+recorded.#findings", status_code=303
    )


@router.post("/findings/{finding_id}/delete")
def delete_finding(
    finding_id: int,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    finding = db.get(HistopathFinding, finding_id)
    if finding is None:
        return RedirectResponse("/histopath?err=No+such+finding.", status_code=303)
    animal_id = finding.animal_id
    log(db, user, "delete", "histopath_finding", finding_id, finding.display_term)
    db.delete(finding)
    db.commit()
    return RedirectResponse(
        f"/histopath/{animal_id}?msg=Diagnosis+removed.#findings", status_code=303
    )


@router.post("/{animal_id}/lungcheck")
async def save_lung_check(
    animal_id: int,
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    check = db.scalar(
        select(LungMetastasisCheck).where(LungMetastasisCheck.animal_id == animal_id)
    )
    if check is None:
        check = LungMetastasisCheck(animal_id=animal_id)
        db.add(check)

    check.examined = form_bool(form, "examined")
    present = form_str(form, "micrometastases_present")
    check.micrometastases_present = (
        None if present == "" else present == "yes"
    )
    check.foci_count = form_int(form, "foci_count")
    check.source_tumor = form_str(form, "source_tumor")
    check.notes = form_str(form, "notes")
    check.examined_by = user.display_name
    check.examined_on = form_date(form, "examined_on") or date.today()

    log(db, user, "update", "lung_met_check", animal_id, "lung micrometastasis check")
    db.commit()
    return RedirectResponse(
        f"/histopath/{animal_id}?msg=Lung+examination+recorded.#lung", status_code=303
    )


@router.post("/{animal_id}/ihc")
async def save_ihc(
    animal_id: int,
    request: Request,
    user: User = Depends(require_pathologist),
    db: Session = Depends(get_db),
):
    form = await request.form()
    block_id = form_int(form, "block_id")
    saved = 0
    for marker in IHC_MARKERS:
        result = form_str(form, f"ihc_{marker}_result")
        if not result:
            continue
        record = db.scalar(
            select(IHCResult).where(
                IHCResult.animal_id == animal_id,
                IHCResult.block_id == block_id,
                IHCResult.marker == marker,
            )
        )
        if record is None:
            record = IHCResult(animal_id=animal_id, block_id=block_id, marker=marker)
            db.add(record)
        record.result = result
        record.intensity = form_str(form, f"ihc_{marker}_intensity")
        record.percent_positive = form_float(form, f"ihc_{marker}_percent")
        record.notes = form_str(form, f"ihc_{marker}_notes")
        record.read_by = user.display_name
        record.read_on = form_date(form, "read_on") or date.today()
        saved += 1

    log(db, user, "update", "ihc", animal_id, f"{saved} marker(s)")
    db.commit()
    return RedirectResponse(
        f"/histopath/{animal_id}?msg=IHC+panel+saved.#ihc", status_code=303
    )


@router.get("/export/findings.csv")
def export_histopath(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            Animal.mouse_id,
            Animal.sex,
            RadiationGroup.code,
            RadiationGroup.radiation_type,
            RadiationGroup.dose_cgy,
            Animal.dob,
            Animal.death_date,
            HistopathFinding.organ,
            HistopathFinding.diagnosis_text,
            Diagnosis.term,
            HistopathFinding.category,
            HistopathFinding.malignancy,
            HistopathFinding.tumor_class,
            HistopathFinding.severity,
            HistopathFinding.distribution,
            HistopathFinding.is_primary_tumor,
            HistopathFinding.is_metastasis,
            HistopathFinding.micrometastasis,
            HistopathFinding.is_cause_of_death,
            HistopathFinding.diagnosed_by,
            HistopathFinding.diagnosed_on,
            HistopathFinding.comment,
        )
        .join(Animal, Animal.id == HistopathFinding.animal_id)
        .outerjoin(RadiationGroup, RadiationGroup.id == Animal.group_id)
        .outerjoin(Diagnosis, Diagnosis.id == HistopathFinding.diagnosis_id)
        .order_by(Animal.mouse_id, HistopathFinding.id)
    ).all()
    header = [
        "mouse_id", "sex", "group", "radiation_type", "dose_cgy", "dob", "death_date",
        "organ", "diagnosis_free_text", "diagnosis_term", "category", "malignancy",
        "tumor_class", "severity", "distribution", "is_primary_tumor", "is_metastasis",
        "micrometastasis", "is_cause_of_death", "diagnosed_by", "diagnosed_on", "comment",
    ]
    return csv_response("histopathology_findings.csv", header, rows)
