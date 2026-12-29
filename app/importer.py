"""Import animals from the study spreadsheet into the database.

Written against ``BNL MICE FINAL.xlsx``, which holds one sheet of males and
one of females with identical columns. The importer is deliberately
conservative:

* A row whose Mouse ID is blank is still imported. The source file contains a
  female that was found dead before her tattoo could be read; dropping her
  would silently change the denominator of a survival analysis.
* Spelling variants that mean the same thing (``2 R`` and ``2R``, ``w`` and
  ``W``, 115 as a number and as text) are normalised, and every normalisation
  is reported so nothing is corrected invisibly.
* Re-running the import updates existing animals rather than duplicating
  them, matched on mouse ID and sex.
* Dates written into the Comments column, such as ``FD 8/28/26``, are read as
  the date of death when the status column says the animal is off study.
* Outcome fields entered in the application are never overwritten by a
  re-import unless the sheet itself marks the animal off study.

The spreadsheet parsing lives in ``sheet_reader.py``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Animal, Cohort, RadiationGroup
from .sheet_reader import (
    FUTURE_GROUPS,
    GROUP_META,
    canon_coat,
    canon_ear,
    canon_group,
    clean,
    date_from_text,
    infer_death,
    parse_date,
    partial_date_from_text,
    read_sheet_rows,
    row_is_blank,
    sex_from_sheet_name,
)


@dataclass
class ImportReport:
    sheets: list[str] = field(default_factory=list)
    rows_read: int = 0
    created: int = 0
    updated: int = 0
    skipped_blank: int = 0
    without_mouse_id: int = 0
    off_study: int = 0
    groups_created: list[str] = field(default_factory=list)
    normalisations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    by_group: dict[str, int] = field(default_factory=dict)
    by_sex: dict[str, int] = field(default_factory=dict)

    def note(self, message: str, bucket: list[str], limit: int = 40) -> None:
        if len(bucket) < limit:
            bucket.append(message)
        elif len(bucket) == limit:
            bucket.append("... further messages of this kind suppressed.")


def ensure_groups(db: Session, include_future: bool = True) -> dict[str, RadiationGroup]:
    """Create the radiation groups named in the scope of work if missing."""
    existing = {g.code: g for g in db.scalars(select(RadiationGroup)).all()}
    catalogue = dict(GROUP_META)
    if include_future:
        catalogue.update(FUTURE_GROUPS)
    for code, meta in catalogue.items():
        if code in existing:
            continue
        label, rad_type, dose, rate, facility, is_control, order = meta
        group = RadiationGroup(
            code=code,
            label=label,
            radiation_type=rad_type,
            dose_cgy=dose,
            dose_rate=rate,
            facility=facility,
            is_control=is_control,
            sort_order=order,
        )
        db.add(group)
        existing[code] = group
    db.flush()
    return existing


def import_workbook(
    db: Session,
    path: str | Path,
    *,
    sheets: tuple[str, ...] = ("MALES ", "FEMALES"),
    cohort_name: str = "NSRL / BNL 2026",
    dry_run: bool = False,
) -> ImportReport:
    """Import or refresh animals from the workbook at ``path``."""
    path = Path(path)
    report = ImportReport()

    cohort = db.scalar(select(Cohort).where(Cohort.name == cohort_name))
    if cohort is None:
        cohort = Cohort(name=cohort_name, facility="Brookhaven National Laboratory (NSRL)")
        db.add(cohort)
        db.flush()

    groups = ensure_groups(db)
    known_codes = set(groups)

    all_animals = db.scalars(select(Animal)).all()
    by_id_sex = {(a.mouse_id, a.sex): a for a in all_animals if a.mouse_id is not None}
    by_source = {a.source_row: a for a in all_animals if a.source_row}

    for sheet_name in sheets:
        try:
            records, problems = read_sheet_rows(path, sheet_name)
        except ValueError as exc:
            report.warnings.append(str(exc))
            continue
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            report.warnings.append(f"Could not read sheet {sheet_name!r}: {exc}")
            continue

        report.sheets.append(sheet_name)
        report.warnings.extend(problems)
        sheet_sex = sex_from_sheet_name(sheet_name)

        for record in records:
            report.rows_read += 1
            source_row = f"{sheet_name.strip()}!{record['_row']}"

            if row_is_blank(record):
                report.skipped_blank += 1
                continue

            sex = clean(record.get("sex")).title()
            if sex not in ("Male", "Female"):
                if sheet_sex:
                    report.note(
                        f"{source_row}: sex blank, taken as {sheet_sex} from the sheet name.",
                        report.normalisations,
                    )
                    sex = sheet_sex
                else:
                    report.warnings.append(
                        f"{source_row}: cannot determine sex, row skipped."
                    )
                    continue

            # --- mouse ID -------------------------------------------------
            raw_id = clean(record.get("mouse_id"))
            mouse_id: int | None
            if raw_id == "":
                mouse_id = None
                report.without_mouse_id += 1
                report.note(
                    f"{source_row}: no Mouse ID. Imported as an unidentified animal so "
                    f"it stays in the study denominator; assign an ID later if one is "
                    f"recovered.",
                    report.warnings,
                )
            else:
                try:
                    mouse_id = int(float(raw_id))
                except ValueError:
                    mouse_id = None
                    report.warnings.append(
                        f"{source_row}: Mouse ID {raw_id!r} is not a number; "
                        f"imported without an ID."
                    )

            # --- group ----------------------------------------------------
            group_raw = clean(record.get("group"))
            group_code = canon_group(group_raw)
            if group_code and group_code not in known_codes:
                group = RadiationGroup(
                    code=group_code, label=f"{group_code} (imported)", sort_order=500
                )
                db.add(group)
                db.flush()
                groups[group_code] = group
                known_codes.add(group_code)
                report.groups_created.append(group_code)
                report.warnings.append(
                    f"{source_row}: group {group_code!r} was not in the known list and "
                    f"has been created. Set its radiation type and dose in "
                    f"Administration."
                )
            group = groups.get(group_code) if group_code else None

            # --- descriptive columns --------------------------------------
            coat_raw = clean(record.get("coat"))
            coat = canon_coat(coat_raw)
            if coat_raw and coat != coat_raw:
                report.note(
                    f"{source_row}: coat {coat_raw!r} read as {coat!r}.",
                    report.normalisations,
                )

            ear_raw = clean(record.get("ear"))
            ear = canon_ear(ear_raw)
            if ear_raw and ear != ear_raw:
                report.note(
                    f"{source_row}: ear notch {ear_raw!r} read as {ear!r}.",
                    report.normalisations,
                )

            comments = clean(record.get("comments"))
            status_raw = clean(record.get("status"))
            dob = parse_date(record.get("dob"))
            on_study = status_raw != "0"

            death_type = ""
            exclude = False
            death_date = None
            status = "alive"
            if not on_study:
                death_type, exclude = infer_death(comments, status_raw)
                death_date = date_from_text(comments)
                if exclude:
                    status = "excluded"
                elif death_type.startswith("euthanized"):
                    status = "euthanized"
                else:
                    status = "dead"
                report.off_study += 1
                if death_date is None:
                    partial = partial_date_from_text(comments)
                    if partial:
                        report.note(
                            f"{source_row}: the comment {comments!r} gives {partial} with "
                            f"no year. The year has not been guessed, because a wrong "
                            f"year is a wrong survival time. Set the date of death on "
                            f"the animal record.",
                            report.warnings,
                        )
                    else:
                        report.note(
                            f"{source_row}: off study but no date could be read from "
                            f"{comments!r}. Set the date of death on the animal record.",
                            report.warnings,
                        )

            # --- locate or create -----------------------------------------
            animal = None
            if mouse_id is not None:
                animal = by_id_sex.get((mouse_id, sex))
            if animal is None:
                animal = by_source.get(source_row)

            is_new = animal is None
            if is_new:
                animal = Animal(mouse_id=mouse_id, sex=sex)
                db.add(animal)

            animal.sex = sex
            # An ID recovered and typed into the application must survive a
            # re-import of the row that still has the ID blank.
            if mouse_id is None and not is_new and animal.mouse_id is not None:
                report.note(
                    f"{source_row}: the sheet still has no Mouse ID, but "
                    f"{animal.mouse_id} was assigned in the application and has "
                    f"been kept.",
                    report.normalisations,
                )
            elif mouse_id is not None or is_new:
                animal.mouse_id = mouse_id
            animal.cohort_id = cohort.id
            animal.group_id = group.id if group else None
            animal.dob = dob

            def keep(current: str, incoming: str) -> str:
                """Never blank out a value someone typed in the application."""
                return incoming if incoming else current

            animal.family = keep(animal.family, clean(record.get("family")))
            animal.generation = keep(animal.generation, clean(record.get("generation")))
            animal.coat = keep(animal.coat, coat)
            animal.ear_notch = keep(animal.ear_notch, ear)
            animal.cage_card = keep(animal.cage_card, clean(record.get("cage_card")))
            animal.crate = keep(animal.crate, clean(record.get("crate")))
            animal.shipping_compartment = keep(
                animal.shipping_compartment, clean(record.get("compartment"))
            )
            animal.comments = keep(animal.comments, comments)
            animal.source_row = source_row

            if not on_study:
                animal.status = status
                animal.on_study = False
                animal.death_type = death_type
                if exclude and not animal.exclusion_reason:
                    animal.exclusion_reason = comments
                if death_date and not animal.death_date:
                    animal.death_date = death_date
                if not animal.death_notes:
                    animal.death_notes = comments
            elif is_new:
                animal.status = "alive"
                animal.on_study = True

            if is_new:
                report.created += 1
            else:
                report.updated += 1

            if mouse_id is not None:
                by_id_sex[(mouse_id, sex)] = animal
            by_source[source_row] = animal

            key = group_code or "(none)"
            report.by_group[key] = report.by_group.get(key, 0) + 1
            report.by_sex[sex] = report.by_sex.get(sex, 0) + 1

    if dry_run:
        db.rollback()
    else:
        db.commit()
    return report
