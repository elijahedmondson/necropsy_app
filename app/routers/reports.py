"""Reporting and exports for the required deliverables.

Survival convention
-------------------
In a lifetime carcinogenesis study a tumour is observed only at necropsy, so
there is no true time of onset. The convention used here, and in the earlier
GRSD study, is to take the animal's age at death as the observation time and
to treat presence of the tumour class at necropsy as the event. Animals alive
at the time of export, and animals that died without that tumour class, are
censored at their age at death or current age.

Every survival export carries ``event`` and ``time_days`` columns ready for
``survfit(Surv(time_days, event) ~ group)`` in R or ``lifelines`` in Python,
plus the underlying dates so the convention can be changed downstream.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from statistics import median

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_user
from ..config import STUDY_ENDPOINT_AGE_DAYS
from ..database import get_db
from ..helpers import csv_response, render
from ..models import (
    Animal,
    Diagnosis,
    EchoExam,
    HistopathFinding,
    LungMetastasisCheck,
    Necropsy,
    RadiationGroup,
    Sample,
    User,
)
from ..protocol import GONAD_ASSUMPTION_NOTE

router = APIRouter(prefix="/reports")

SURVIVAL_NOTE = (
    "Time is age in days. For tumour-free curves the event is the presence of "
    "that tumour class at necropsy and the observation time is age at death, "
    "because tumours are detected only at necropsy. Animals still alive are "
    "censored at their current age."
)


# --------------------------------------------------------------------------
# Shared assembly
# --------------------------------------------------------------------------


def _animal_rows(db: Session, include_excluded: bool = False):
    stmt = (
        select(Animal)
        .options(selectinload(Animal.group), selectinload(Animal.cohort))
        .order_by(Animal.sex, Animal.mouse_id)
    )
    if not include_excluded:
        stmt = stmt.where(Animal.status != "excluded")
    return db.scalars(stmt).all()


def _tumor_classes_by_animal(db: Session) -> dict[int, set[str]]:
    """Which tumour classes were diagnosed in each animal."""
    out: dict[int, set[str]] = defaultdict(set)
    rows = db.execute(
        select(
            HistopathFinding.animal_id,
            HistopathFinding.tumor_class,
            HistopathFinding.category,
            HistopathFinding.is_metastasis,
        ).where(HistopathFinding.category == "neoplastic")
    ).all()
    for animal_id, tumor_class, _category, is_metastasis in rows:
        if is_metastasis:
            # A metastasis is not an independent primary for incidence counts.
            continue
        if tumor_class:
            out[animal_id].add(tumor_class)
    return out


def _animals_with_histopath(db: Session) -> set[int]:
    """Animals that have had any microscopic finding recorded.

    This is the correct denominator for an incidence: an animal counts once
    its slides have been read, whether or not a tumour was found.
    """
    return {
        animal_id
        for (animal_id,) in db.execute(
            select(HistopathFinding.animal_id).distinct()
        ).all()
    }


# Only these two statuses are deaths. "excluded" and "missing" animals must
# not be scored as events, or the survival curves overstate mortality.
DEATH_STATUSES = ("dead", "euthanized")


def _survival_record(animal: Animal, today: date) -> dict:
    age_at_death = animal.age_at_death_days
    current_age = animal.current_age_days
    died = animal.status in DEATH_STATUSES
    if died:
        time_days = age_at_death
        death_event = 1
    else:
        # Alive, excluded or missing: censored at whatever age is known.
        time_days = age_at_death if age_at_death is not None else current_age
        death_event = 0
    return {
        "time_days": time_days,
        "death_event": death_event,
        "age_at_death": age_at_death,
        "current_age": current_age,
        "usable": time_days is not None,
    }


# --------------------------------------------------------------------------
# Overview page
# --------------------------------------------------------------------------


@router.get("")
def reports_home(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    animals = _animal_rows(db)
    classes = _tumor_classes_by_animal(db)
    read = _animals_with_histopath(db)
    today = date.today()

    summary: dict[tuple[str, str], dict] = {}
    for animal in animals:
        code = animal.group.code if animal.group else "(no group)"
        key = (code, animal.sex)
        entry = summary.setdefault(
            key,
            {
                "group": animal.group,
                "code": code,
                "sex": animal.sex,
                "n": 0,
                "alive": 0,
                "died": 0,
                "necropsied": 0,
                "read": 0,
                "with_tumor": 0,
                "solid": 0,
                "leuk": 0,
                "ages": [],
                "order": animal.group.sort_order if animal.group else 999,
            },
        )
        entry["n"] += 1
        if animal.status == "alive":
            entry["alive"] += 1
        elif animal.status in DEATH_STATUSES:
            entry["died"] += 1
            if animal.age_at_death_days is not None:
                entry["ages"].append(animal.age_at_death_days)
        if animal.id in read:
            entry["read"] += 1
        found = classes.get(animal.id)
        if found:
            entry["with_tumor"] += 1
            if "solid" in found:
                entry["solid"] += 1
            if "leukemia/lymphoma" in found or "round cell" in found:
                entry["leuk"] += 1

    necropsy_by_animal = {
        animal_id
        for (animal_id,) in db.execute(select(Necropsy.animal_id)).all()
    }
    for animal in animals:
        code = animal.group.code if animal.group else "(no group)"
        if animal.id in necropsy_by_animal:
            summary[(code, animal.sex)]["necropsied"] += 1

    rows = sorted(summary.values(), key=lambda r: (r["order"], r["code"], r["sex"]))
    for row in rows:
        ages = row["ages"]
        row["median_age"] = round(median(ages)) if ages else None
        row["mean_age"] = round(sum(ages) / len(ages)) if ages else None
        # The denominator is animals whose slides have been read, which is
        # what the page says it is, not animals that turned out to have a
        # tumour.
        denominator = row["read"]
        row["solid_pct"] = (
            round(row["solid"] / denominator * 100, 1) if denominator else None
        )
        row["leuk_pct"] = (
            round(row["leuk"] / denominator * 100, 1) if denominator else None
        )

    # Quality checks worth seeing before an annual report goes out.
    qc = {
        "dead_without_necropsy": db.scalar(
            select(func.count())
            .select_from(Animal)
            .outerjoin(Necropsy, Necropsy.animal_id == Animal.id)
            .where(Animal.status.in_(("dead", "euthanized")), Necropsy.id.is_(None))
        ) or 0,
        "necropsy_in_progress": db.scalar(
            select(func.count()).select_from(Necropsy).where(Necropsy.status == "in progress")
        ) or 0,
        "necropsy_without_diagnosis": 0,
        "missing_dob": db.scalar(
            select(func.count()).select_from(Animal).where(Animal.dob.is_(None))
        ) or 0,
        "missing_death_date": db.scalar(
            select(func.count())
            .select_from(Animal)
            .where(Animal.status.in_(("dead", "euthanized")), Animal.death_date.is_(None))
        ) or 0,
        "no_mouse_id": db.scalar(
            select(func.count()).select_from(Animal).where(Animal.mouse_id.is_(None))
        ) or 0,
        "samples_unlocated": db.scalar(
            select(func.count())
            .select_from(Sample)
            .where(
                Sample.collected.is_(True),
                Sample.freezer == "",
                Sample.box == "",
                Sample.sample_type != "FFPE cassette",
            )
        ) or 0,
        "required_not_collected": db.scalar(
            select(func.count())
            .select_from(Sample)
            .join(Necropsy, Necropsy.id == Sample.necropsy_id)
            .where(
                Sample.required.is_(True),
                Sample.collected.is_(False),
                Necropsy.status != "in progress",
            )
        ) or 0,
    }

    diagnosed_ids = read
    completed = set(
        a
        for (a,) in db.execute(
            select(Necropsy.animal_id).where(Necropsy.status != "in progress")
        ).all()
    )
    qc["necropsy_without_diagnosis"] = len(completed - diagnosed_ids)

    # Solid-tumour mice whose lungs have not been checked for micrometastases.
    solid_ids = {aid for aid, found in classes.items() if "solid" in found}
    checked = {
        a
        for (a,) in db.execute(
            select(LungMetastasisCheck.animal_id).where(
                LungMetastasisCheck.examined.is_(True)
            )
        ).all()
    }
    qc["lung_check_outstanding"] = len(solid_ids - checked)

    totals = {
        "animals": len(animals),
        "alive": sum(1 for a in animals if a.status == "alive"),
        "died": sum(1 for a in animals if a.status in DEATH_STATUSES),
        "diagnosed": len(diagnosed_ids),
    }

    return render(
        request,
        "reports/home.html",
        {
            "rows": rows,
            "qc": qc,
            "totals": totals,
            "survival_note": SURVIVAL_NOTE,
            "endpoint_age": STUDY_ENDPOINT_AGE_DAYS,
            "gonad_note": GONAD_ASSUMPTION_NOTE,
        },
    )


# --------------------------------------------------------------------------
# Survival exports
# --------------------------------------------------------------------------


@router.get("/survival.csv")
def survival_export(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    include_excluded = request.query_params.get("include_excluded") == "1"
    animals = _animal_rows(db, include_excluded)
    classes = _tumor_classes_by_animal(db)
    today = date.today()

    header = [
        "mouse_id", "sex", "group", "radiation_type", "dose_cgy", "dose_rate",
        "facility", "cohort", "dob", "death_date", "status", "death_type",
        "time_days", "overall_event",
        "solid_tumor_present", "solid_tumor_free_event",
        "leukemia_lymphoma_present", "leukemia_lymphoma_free_event",
        "any_neoplasm_present", "necropsied", "diagnosed",
        "on_study", "usable_for_survival", "exclusion_reason",
    ]
    rows = []
    necropsied = {a for (a,) in db.execute(select(Necropsy.animal_id)).all()}
    read = _animals_with_histopath(db)

    for animal in animals:
        record = _survival_record(animal, today)
        found = classes.get(animal.id, set())
        solid = "solid" in found
        leuk = "leukemia/lymphoma" in found or "round cell" in found
        rows.append([
            animal.mouse_id,
            animal.sex,
            animal.group.code if animal.group else "",
            animal.group.radiation_type if animal.group else "",
            animal.group.dose_cgy if animal.group else "",
            animal.group.dose_rate if animal.group else "",
            animal.group.facility if animal.group else "",
            animal.cohort.name if animal.cohort else "",
            animal.dob,
            animal.death_date,
            animal.status,
            animal.death_type,
            record["time_days"],
            record["death_event"],
            int(solid),
            int(solid),
            int(leuk),
            int(leuk),
            int(bool(found)),
            int(animal.id in necropsied),
            int(animal.id in read),
            int(animal.on_study),
            int(record["usable"]),
            animal.exclusion_reason,
        ])

    return csv_response("survival.csv", header, rows)


# --------------------------------------------------------------------------
# Tumour spectrum
# --------------------------------------------------------------------------


@router.get("/spectrum")
def spectrum_page(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            RadiationGroup.code,
            RadiationGroup.sort_order,
            Animal.sex,
            HistopathFinding.organ,
            Diagnosis.term,
            HistopathFinding.diagnosis_text,
            HistopathFinding.tumor_class,
            func.count(func.distinct(HistopathFinding.animal_id)),
        )
        .join(Animal, Animal.id == HistopathFinding.animal_id)
        .outerjoin(RadiationGroup, RadiationGroup.id == Animal.group_id)
        .outerjoin(Diagnosis, Diagnosis.id == HistopathFinding.diagnosis_id)
        .where(
            HistopathFinding.category == "neoplastic",
            HistopathFinding.is_metastasis.is_(False),
        )
        .group_by(
            RadiationGroup.code,
            RadiationGroup.sort_order,
            Animal.sex,
            HistopathFinding.organ,
            Diagnosis.term,
            HistopathFinding.diagnosis_text,
            HistopathFinding.tumor_class,
        )
    ).all()

    # Denominators: animals with any histopathology read, by group and sex.
    # Grouped in Python rather than with a concatenated SQL key, because
    # SQLite has no CONCAT function.
    denominator_rows = db.execute(
        select(
            RadiationGroup.code,
            Animal.sex,
            func.count(func.distinct(Animal.id)),
        )
        .select_from(Animal)
        .join(HistopathFinding, HistopathFinding.animal_id == Animal.id)
        .outerjoin(RadiationGroup, RadiationGroup.id == Animal.group_id)
        .group_by(RadiationGroup.code, Animal.sex)
    ).all()
    denominators = {
        f"{code or '(no group)'}|{sex}": count
        for code, sex, count in denominator_rows
    }

    table: dict[tuple[str, str], dict] = {}
    columns: list[tuple[str, int]] = []
    for code, order, sex, organ, term, free_text, tumor_class, count in rows:
        code = code or "(no group)"
        label = term or free_text or "(unspecified)"
        key = (organ or "(unspecified)", label)
        entry = table.setdefault(key, {"tumor_class": tumor_class, "cells": {}, "total": 0})
        entry["cells"][(code, sex)] = entry["cells"].get((code, sex), 0) + count
        entry["total"] += count
        if (code, order or 999) not in columns:
            columns.append((code, order or 999))

    column_codes = [c for c, _ in sorted(set(columns), key=lambda x: (x[1], x[0]))]
    sexes = ["Female", "Male"]

    spectrum = sorted(
        (
            {"organ": organ, "term": term, **data}
            for (organ, term), data in table.items()
        ),
        key=lambda r: (-r["total"], r["organ"], r["term"]),
    )

    return render(
        request,
        "reports/spectrum.html",
        {
            "spectrum": spectrum,
            "column_codes": column_codes,
            "sexes": sexes,
            "denominators": denominators,
        },
    )


@router.get("/spectrum.csv")
def spectrum_export(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            RadiationGroup.code,
            RadiationGroup.radiation_type,
            RadiationGroup.dose_cgy,
            RadiationGroup.dose_rate,
            Animal.sex,
            HistopathFinding.organ,
            Diagnosis.term,
            HistopathFinding.diagnosis_text,
            HistopathFinding.tumor_class,
            HistopathFinding.malignancy,
            func.count(func.distinct(HistopathFinding.animal_id)),
        )
        .join(Animal, Animal.id == HistopathFinding.animal_id)
        .outerjoin(RadiationGroup, RadiationGroup.id == Animal.group_id)
        .outerjoin(Diagnosis, Diagnosis.id == HistopathFinding.diagnosis_id)
        .where(
            HistopathFinding.category == "neoplastic",
            HistopathFinding.is_metastasis.is_(False),
        )
        .group_by(
            RadiationGroup.code,
            RadiationGroup.radiation_type,
            RadiationGroup.dose_cgy,
            RadiationGroup.dose_rate,
            Animal.sex,
            HistopathFinding.organ,
            Diagnosis.term,
            HistopathFinding.diagnosis_text,
            HistopathFinding.tumor_class,
            HistopathFinding.malignancy,
        )
        .order_by(RadiationGroup.sort_order, Animal.sex, HistopathFinding.organ)
    ).all()

    denominator_rows = db.execute(
        select(
            RadiationGroup.code,
            Animal.sex,
            func.count(func.distinct(Animal.id)),
        )
        .select_from(Animal)
        .join(HistopathFinding, HistopathFinding.animal_id == Animal.id)
        .outerjoin(RadiationGroup, RadiationGroup.id == Animal.group_id)
        .group_by(RadiationGroup.code, Animal.sex)
    ).all()
    denominators = {
        f"{code or ''}|{sex}": count for code, sex, count in denominator_rows
    }

    header = [
        "group", "radiation_type", "dose_cgy", "dose_rate", "sex", "organ",
        "diagnosis", "tumor_class", "malignancy", "animals_affected",
        "animals_examined", "incidence_percent",
    ]
    out = []
    for (code, rtype, dose, rate, sex, organ, term, free_text, tclass, malignancy,
         count) in rows:
        denominator = denominators.get(f"{code or ''}|{sex}", 0)
        incidence = round(count / denominator * 100, 2) if denominator else ""
        out.append([
            code, rtype, dose, rate, sex, organ, term or free_text, tclass,
            malignancy, count, denominator, incidence,
        ])
    return csv_response("tumor_spectrum.csv", header, out)


# --------------------------------------------------------------------------
# Biobank manifest and the tidy study file
# --------------------------------------------------------------------------


@router.get("/btsc_manifest.csv")
def btsc_manifest(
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
            RadiationGroup.dose_rate,
            RadiationGroup.facility,
            Animal.dob,
            Animal.death_date,
            Animal.death_type,
            Animal.biobank_satellite,
            Sample.sample_type,
            Sample.tissue,
            Sample.laterality,
            Sample.preservation,
            Sample.protocol_set,
            Sample.collected,
            Sample.collected_on,
            Sample.container_label,
            Sample.cassette_number,
            Sample.freezer,
            Sample.box,
            Sample.position,
            Sample.shipped_on,
            Sample.shipped_to,
            Sample.notes,
        )
        .join(Animal, Animal.id == Sample.animal_id)
        .outerjoin(RadiationGroup, RadiationGroup.id == Animal.group_id)
        .where(Sample.destination == "BTSC", Sample.collected.is_(True))
        .order_by(Animal.mouse_id, Sample.sort_order)
    ).all()

    header = [
        "mouse_id", "sex", "group", "radiation_type", "dose_cgy", "dose_rate",
        "facility", "dob", "death_date", "death_type", "satellite_animal",
        "sample_type", "tissue", "laterality", "preservation", "protocol_set",
        "collected", "collected_on", "container_label", "cassette_number",
        "freezer", "box", "position", "shipped_on", "shipped_to", "notes",
    ]
    return csv_response("btsc_manifest.csv", header, rows)


@router.get("/osdr.csv")
def osdr_export(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """One tidy row per animal, suitable for an OSDR submission."""
    animals = _animal_rows(db, include_excluded=True)
    classes = _tumor_classes_by_animal(db)

    necropsies = {
        n.animal_id: n
        for n in db.scalars(select(Necropsy)).all()
    }
    diagnoses_by_animal: dict[int, list[str]] = defaultdict(list)
    for animal_id, term, free_text, organ in db.execute(
        select(
            HistopathFinding.animal_id,
            Diagnosis.term,
            HistopathFinding.diagnosis_text,
            HistopathFinding.organ,
        ).outerjoin(Diagnosis, Diagnosis.id == HistopathFinding.diagnosis_id)
    ).all():
        label = term or free_text or ""
        if organ:
            label = f"{organ}: {label}"
        diagnoses_by_animal[animal_id].append(label)

    sample_counts = dict(
        db.execute(
            select(Sample.animal_id, func.count())
            .where(Sample.collected.is_(True))
            .group_by(Sample.animal_id)
        ).all()
    )
    echo_counts = dict(
        db.execute(
            select(EchoExam.animal_id, func.count()).group_by(EchoExam.animal_id)
        ).all()
    )
    lung_checks = {
        c.animal_id: c for c in db.scalars(select(LungMetastasisCheck)).all()
    }

    header = [
        "mouse_id", "sex", "strain", "group", "radiation_type", "dose_cgy",
        "dose_rate", "facility", "cohort", "dob", "family", "generation",
        "coat_color", "ear_notch", "cage_card", "status", "death_date",
        "age_at_death_days", "death_type", "on_study", "exclusion_reason",
        "necropsy_date", "prosector", "body_weight_g", "body_condition_score",
        "autolysis", "heart_weight_mg", "lv_mass_mg", "rv_mass_mg",
        "gross_summary", "n_diagnoses", "diagnoses", "has_solid_tumor",
        "has_leukemia_lymphoma", "lung_examined", "lung_micrometastases",
        "samples_collected", "echo_exams", "biobank_satellite", "echo_subset",
    ]
    rows = []
    for animal in animals:
        necropsy = necropsies.get(animal.id)
        found = classes.get(animal.id, set())
        lung = lung_checks.get(animal.id)
        labels = diagnoses_by_animal.get(animal.id, [])
        rows.append([
            animal.mouse_id,
            animal.sex,
            "HS/Npt",
            animal.group.code if animal.group else "",
            animal.group.radiation_type if animal.group else "",
            animal.group.dose_cgy if animal.group else "",
            animal.group.dose_rate if animal.group else "",
            animal.group.facility if animal.group else "",
            animal.cohort.name if animal.cohort else "",
            animal.dob,
            animal.family,
            animal.generation,
            animal.coat,
            animal.ear_notch,
            animal.cage_card,
            animal.status,
            animal.death_date,
            animal.age_at_death_days,
            animal.death_type,
            int(animal.on_study),
            animal.exclusion_reason,
            necropsy.necropsy_date if necropsy else "",
            necropsy.prosector if necropsy else "",
            necropsy.body_weight_g if necropsy else "",
            necropsy.body_condition_score if necropsy else "",
            necropsy.autolysis if necropsy else "",
            necropsy.heart_weight_mg if necropsy else "",
            necropsy.lv_mass_mg if necropsy else "",
            necropsy.rv_mass_mg if necropsy else "",
            necropsy.gross_summary if necropsy else "",
            len(labels),
            "; ".join(labels),
            int("solid" in found),
            int("leukemia/lymphoma" in found or "round cell" in found),
            int(bool(lung and lung.examined)),
            "" if not lung or lung.micrometastases_present is None
            else int(lung.micrometastases_present),
            sample_counts.get(animal.id, 0),
            echo_counts.get(animal.id, 0),
            int(animal.biobank_satellite),
            int(animal.echo_subset),
        ])
    return csv_response("osdr_animal_level.csv", header, rows)


@router.get("/qc")
def qc_page(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Lists of the records behind each quality check, so they can be fixed."""
    dead_no_necropsy = db.scalars(
        select(Animal)
        .options(selectinload(Animal.group))
        .outerjoin(Necropsy, Necropsy.animal_id == Animal.id)
        .where(Animal.status.in_(("dead", "euthanized")), Necropsy.id.is_(None))
        .order_by(Animal.death_date.desc().nulls_last())
        .limit(200)
    ).all()

    in_progress = db.scalars(
        select(Necropsy)
        .options(selectinload(Necropsy.animal))
        .where(Necropsy.status == "in progress")
        .order_by(Necropsy.necropsy_date)
        .limit(200)
    ).all()

    missing_dates = db.scalars(
        select(Animal)
        .where(
            Animal.status.in_(("dead", "euthanized")),
            Animal.death_date.is_(None),
        )
        .limit(200)
    ).all()

    required_missing = db.execute(
        select(Animal.id, Animal.mouse_id, Animal.sex, Sample.tissue, Sample.not_collected_reason)
        .join(Sample, Sample.animal_id == Animal.id)
        .join(Necropsy, Necropsy.id == Sample.necropsy_id)
        .where(
            Sample.required.is_(True),
            Sample.collected.is_(False),
            Necropsy.status != "in progress",
        )
        .order_by(Animal.mouse_id)
        .limit(300)
    ).all()

    classes = _tumor_classes_by_animal(db)
    solid_ids = {aid for aid, found in classes.items() if "solid" in found}
    checked = {
        a
        for (a,) in db.execute(
            select(LungMetastasisCheck.animal_id).where(
                LungMetastasisCheck.examined.is_(True)
            )
        ).all()
    }
    lung_outstanding = db.scalars(
        select(Animal).where(Animal.id.in_(solid_ids - checked)).limit(200)
    ).all() if (solid_ids - checked) else []

    no_id = db.scalars(select(Animal).where(Animal.mouse_id.is_(None)).limit(50)).all()

    return render(
        request,
        "reports/qc.html",
        {
            "dead_no_necropsy": dead_no_necropsy,
            "in_progress": in_progress,
            "missing_dates": missing_dates,
            "required_missing": required_missing,
            "lung_outstanding": lung_outstanding,
            "no_id": no_id,
        },
    )
