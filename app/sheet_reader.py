"""Reading and cleaning the study spreadsheet.

Kept free of database imports so the parsing can be tested on its own against
the real workbook. ``importer.py`` adds the database side on top.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------
# Group metadata
# --------------------------------------------------------------------------

# code -> (label, radiation type, dose cGy, dose rate, facility, is control, order)
GroupMeta = tuple[str, str, float | None, str, str, bool, int]

GROUP_META: dict[str, GroupMeta] = {
    "\u03b3-75": ("Gamma 75 cGy, acute", "gamma", 75.0, "acute", "NSRL", False, 10),
    "\u03b3-150": ("Gamma 150 cGy, acute", "gamma", 150.0, "acute", "NSRL", False, 20),
    "\u03b3-300": ("Gamma 300 cGy, acute", "gamma", 300.0, "acute", "NSRL", False, 30),
    "GCR-45": ("GCRsim 45 cGy, acute", "GCRsim", 45.0, "acute", "NSRL", False, 40),
    "GCR-75": ("GCRsim 75 cGy, acute", "GCRsim", 75.0, "acute", "NSRL", False, 50),
    "GCR-150": ("GCRsim 150 cGy, acute", "GCRsim", 150.0, "acute", "NSRL", False, 60),
    "Fe-10": ("56Fe 10 cGy, acute", "Fe", 10.0, "acute", "NSRL", False, 70),
    "Fe-20": ("56Fe 20 cGy, acute", "Fe", 20.0, "acute", "NSRL", False, 80),
    "Fe-40": ("56Fe 40 cGy, acute", "Fe", 40.0, "acute", "NSRL", False, 90),
    "CTRL-\u00d8": ("Sham irradiated control", "control", 0.0, "none", "NSRL", True, 100),
}

# Named in the scope of work but not in this shipment. Created so the study
# structure is complete from the start.
FUTURE_GROUPS: dict[str, GroupMeta] = {
    "GCR-45-FX": ("GCRsim 45 cGy, fractionated", "GCRsim", 45.0, "fractionated", "NSRL", False, 45),
    "LDR-\u03b3-150": ("Low dose rate gamma 150 cGy", "gamma", 150.0, "low dose rate", "CSU", False, 110),
    "LDR-n-45": ("Low dose rate neutron 45 cGy", "neutron", 45.0, "low dose rate", "CSU", False, 120),
    "CSU-CTRL-SH": ("CSU control, shielded neutron irradiator", "control", 0.0, "none", "CSU", True, 130),
    "CSU-CTRL-VIV": ("CSU control, static caging in vivarium", "control", 0.0, "none", "CSU", True, 140),
}

GROUP_ALIASES = {
    "g-75": "\u03b3-75", "gamma-75": "\u03b3-75", "y-75": "\u03b3-75",
    "g-150": "\u03b3-150", "gamma-150": "\u03b3-150", "y-150": "\u03b3-150",
    "g-300": "\u03b3-300", "gamma-300": "\u03b3-300", "y-300": "\u03b3-300",
    "ctrl-0": "CTRL-\u00d8", "ctrl": "CTRL-\u00d8", "control": "CTRL-\u00d8",
    "ctrl-o": "CTRL-\u00d8",
}

COAT_CANON = {"cb": "CB", "b": "B", "g": "G", "lb": "LB", "w": "W"}

EAR_CANON = {
    "r": "R", "l": "L", "2r": "2R", "2l": "2L",
    "r+l": "R+L", "l+r": "R+L", "rl": "R+L",
}

HEADER_ALIASES = {
    "crate": "crate",
    "shipping compartment /cage number": "compartment",
    "shipping compartment/cage number": "compartment",
    "shipping compartment / cage number": "compartment",
    "cage card #": "cage_card",
    "cage card": "cage_card",
    "ear": "ear",
    "coat": "coat",
    "mouse id": "mouse_id",
    "mouse id #": "mouse_id",
    "family": "family",
    "gen": "generation",
    "generation": "generation",
    "dob": "dob",
    "sex": "sex",
    "group (type-cgy)": "group",
    "group": "group",
    "status": "status",
    "comments": "comments",
}

_DATE_IN_TEXT = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})")
# A month and day with no year, as in "8/28-euthz hydrocephalus". The year is
# deliberately not guessed: a wrong year is a wrong survival time, and these
# are rare enough to confirm by hand. The lookahead rejects a third number
# (that would be a full date) but allows a separator followed by text.
_PARTIAL_DATE_IN_TEXT = re.compile(r"(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?!\d|[/-]\d)")

EXCLUSION_MARKERS = ("exclude", "excluded")

# The data-validation block sits in columns far to the right of the real data.
# Anything at or past this index is ignored when mapping headers.
_MAX_DATA_COLUMN = 20


# --------------------------------------------------------------------------
# Cleaning
# --------------------------------------------------------------------------


def clean(value: Any) -> str:
    """Trim a cell to a string, without turning 115 into '115.0'."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d/%m/%Y", "%m-%d-%Y", "%m-%d-%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def date_from_text(text: str) -> date | None:
    """Pull a date such as 8/28/26 out of a free-text comment."""
    match = _DATE_IN_TEXT.search(text or "")
    if not match:
        return None
    month, day, year = (int(g) for g in match.groups())
    if year < 100:
        year += 2000
    try:
        return date(year, month, day)
    except ValueError:
        return None


def partial_date_from_text(text: str) -> str | None:
    """Return a month/day found with no year, e.g. "8/28", else None.

    The caller reports this so a person can set the real date. Guessing the
    year would put a fabricated survival time into the analysis.
    """
    if date_from_text(text):
        return None
    match = _PARTIAL_DATE_IN_TEXT.search(text or "")
    if not match:
        return None
    month, day = (int(g) for g in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{month}/{day}"


def canon_group(raw: str) -> str:
    text = (raw or "").strip()
    if text in GROUP_META or text in FUTURE_GROUPS:
        return text
    return GROUP_ALIASES.get(text.lower(), text)


def canon_coat(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    return COAT_CANON.get(text.lower(), text.upper())


def canon_ear(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    key = text.lower().replace(" ", "")
    return EAR_CANON.get(key, text.upper().replace(" ", ""))


def infer_death(comment: str, status_value: Any) -> tuple[str, bool]:
    """Return (death_type, exclude_from_study) read from a comment."""
    text = (comment or "").lower()
    exclude = any(marker in text for marker in EXCLUSION_MARKERS)
    if "found dead" in text or re.search(r"\bfd\b", text):
        return "found dead", exclude
    if "accident" in text:
        return "accident", exclude
    if "euthan" in text or "euthz" in text or "euthd" in text:
        return "euthanized - other", exclude
    if "died" in text or "dead" in text:
        return "found dead", exclude
    if clean(status_value) == "0":
        return "unknown", exclude
    return "", exclude


# --------------------------------------------------------------------------
# Sheet reading
# --------------------------------------------------------------------------


def map_headers(header_row: Iterable[Any]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, cell in enumerate(header_row):
        if index >= _MAX_DATA_COLUMN:
            break
        key = clean(cell).lower().rstrip(":").strip()
        if not key:
            continue
        canon = HEADER_ALIASES.get(key)
        if canon and canon not in mapping:
            mapping[canon] = index
    return mapping


def resolve_sheet(available: Iterable[str], wanted: str) -> str | None:
    """Find a sheet by name, forgiving whitespace and case.

    The males sheet in the source workbook is named ``"MALES "`` with a
    trailing space. Nobody types that, and stripping it on the way in would
    otherwise mean the sheet is never found.
    """
    names = list(available)
    if wanted in names:
        return wanted
    target = wanted.strip().casefold()
    for actual in names:
        if actual.strip().casefold() == target:
            return actual
    return None


def read_sheet_rows(
    path: str | Path, sheet_name: str
) -> tuple[list[dict[str, Any]], list[str]]:
    """Read one sheet into dictionaries keyed by canonical column name."""
    import openpyxl

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        actual = resolve_sheet(workbook.sheetnames, sheet_name)
        if actual is None:
            raise ValueError(
                f"Sheet {sheet_name!r} is not in this workbook. "
                f"Available sheets: {', '.join(workbook.sheetnames)}"
            )
        sheet = workbook[actual]
        rows = sheet.iter_rows(values_only=True)
        try:
            header = next(rows)
        except StopIteration:
            return [], [f"Sheet {sheet_name!r} is empty."]

        columns = map_headers(header)
        problems: list[str] = []
        for required in ("sex", "group", "status"):
            if required not in columns:
                problems.append(
                    f"Column for {required!r} was not found in sheet {sheet_name!r}."
                )

        records: list[dict[str, Any]] = []
        for number, raw in enumerate(rows, start=2):
            record: dict[str, Any] = {"_row": number, "_sheet": sheet_name}
            for key, index in columns.items():
                record[key] = raw[index] if index < len(raw) else None
            records.append(record)
        return records, problems
    finally:
        workbook.close()


def row_is_blank(record: dict[str, Any]) -> bool:
    return not any(
        clean(record.get(key))
        for key in ("mouse_id", "sex", "group", "cage_card", "dob", "comments")
    )


def sex_from_sheet_name(sheet_name: str) -> str:
    upper = (sheet_name or "").upper()
    if "FEMALE" in upper:
        return "Female"
    if "MALE" in upper:
        return "Male"
    return ""
