"""Protocol definitions derived from the study documents.

Two sources feed this module:

* ``full version grsd necropsy sop 2016.docx`` - the bench procedure, which
  fixes the order organs come out and which containers they go into.
* ``Scope of Work.docx`` / Attachment B of 80JSC026Q0003 - which fixes the
  BTSC block layout, the frozen-tissue satellite set, and the tail snip.

Everything here is data rather than hard-coded logic, so the protocol can be
adjusted without touching the rest of the application.

One assumption is flagged for confirmation: Attachment B names the ovary in
the satellite frozen and fixed tissue lists but does not name a male gonad.
The male equivalent is taken to be the testis. ``GONAD_ASSUMPTION_NOTE``
carries that caveat into the interface and the exports.
"""
from __future__ import annotations

from typing import Any

GONAD_ASSUMPTION_NOTE = (
    "Attachment B lists ovary (left frozen, right fixed) but names no male gonad. "
    "This application substitutes testis for males. Confirm with the Space "
    "Radiation Element before the first male satellite necropsy."
)

# --------------------------------------------------------------------------
# Controlled vocabularies
# --------------------------------------------------------------------------

SEXES = ["Male", "Female"]

ANIMAL_STATUSES = ["alive", "dead", "euthanized", "excluded", "missing"]

DEATH_TYPES = [
    "found dead",
    "euthanized - moribund",
    "euthanized - tumor burden",
    "euthanized - study endpoint (800 days)",
    "euthanized - other",
    "accident",
    "unknown",
]

EUTHANASIA_METHODS = [
    "CO2 inhalation",
    "CO2 inhalation with cervical dislocation",
    "isoflurane overdose",
    "exsanguination under anesthesia",
    "found dead - not euthanized",
    "other",
]

AUTOLYSIS_GRADES = ["none", "mild", "moderate", "marked"]

BODY_CONDITION_SCORES = [
    (1, "1 - emaciated, segmentation of vertebral column prominent"),
    (2, "2 - underconditioned, segmentation of vertebral column evident"),
    (3, "3 - well conditioned, vertebrae and pelvic bones not prominent"),
    (4, "4 - overconditioned, spine a continuous column"),
    (5, "5 - obese, mouse smooth and bulky"),
]

NECROPSY_STATUSES = ["in progress", "complete", "trimmed", "submitted", "reviewed"]

PRESERVATION_METHODS = [
    "NBF (10% neutral buffered formalin)",
    "Formical-4 (decalcification)",
    "RNAlater",
    "snap frozen (LN2)",
    "cryopreservation media",
    "air dried",
    "70% ethanol",
    "none",
]

SAMPLE_TYPES = [
    "tail snip",
    "FFPE cassette",
    "frozen tissue",
    "RNAlater",
    "cryopreserved cells",
    "blood smear",
    "blood",
    "hindlimb",
    "other",
]

SAMPLE_DESTINATIONS = [
    "BTSC",
    "local histopathology",
    "VTH",
    "genomics / future studies",
    "discretionary",
]

PROTOCOL_SETS = [
    "all mice",
    "satellite (Attachment B)",
    "lesion-driven",
    "cardiovascular",
    "ad hoc",
]

LATERALITY = ["", "left", "right", "bilateral", "midline"]

SEVERITY_GRADES = ["", "minimal", "mild", "moderate", "marked", "severe"]

DISTRIBUTION_TERMS = [
    "",
    "focal",
    "multifocal",
    "locally extensive",
    "diffuse",
    "multifocal to coalescing",
]

MALIGNANCY_TERMS = ["benign", "malignant", "uncertain", "not applicable"]

TUMOR_CLASSES = ["solid", "round cell", "leukemia/lymphoma", "not applicable"]

IHC_MARKERS = ["CD45", "CD3", "B220", "Iba1", "MPO"]

IHC_RESULTS = ["not done", "positive", "negative", "equivocal"]

SLIDE_STAINS = [
    "H&E",
    "Masson trichrome",
    "IHC - CD45",
    "IHC - CD3",
    "IHC - B220",
    "IHC - Iba1",
    "IHC - MPO",
    "unstained",
    "other",
]

ECHO_TIMEPOINTS = [
    "baseline (pre-irradiation)",
    "100 days post-irradiation",
    "200 days post-irradiation",
    "400 days post-irradiation",
    "800 days of age (terminal)",
]

OBSERVATION_ACTIONS = ["none", "monitor", "recheck tomorrow", "euthanize"]

GROSS_FINDING_TERMS = [
    "mass / nodule",
    "enlargement",
    "pallor",
    "congestion",
    "hemorrhage",
    "discoloration",
    "atrophy",
    "cyst",
    "adhesion",
    "effusion / fluid",
    "abscess",
    "ulceration",
    "thickening",
    "irregular surface",
    "firm texture",
    "other",
]

COAT_COLORS = {
    "CB": "Cream Brown",
    "B": "Black",
    "G": "Grey",
    "LB": "Light Brown/Tan",
    "W": "White",
}

EAR_NOTCHES = {
    "R": "Right ear notch",
    "L": "Left ear notch",
    "2R": "Two notches, right ear",
    "2L": "Two notches, left ear",
    "R+L": "Notch in right and left ear",
}

# From the TATTOO SCHEME sheet: a leading letter encodes the hundreds digit.
TATTOO_PREFIX_MAP = {
    "A": 10, "F": 11, "G": 12, "H": 13, "K": 14, "N": 15,
    "P": 16, "T": 17, "V": 18, "X": 19, "Y": 20, "Z": 21,
}


def decode_tattoo(tattoo: str) -> int | None:
    """Translate a tail tattoo such as ``F24`` into the mouse ID 1124."""
    if not tattoo:
        return None
    text = tattoo.strip().upper().replace(" ", "")
    if text.isdigit():
        return int(text)
    prefix, rest = text[0], text[1:]
    if prefix in TATTOO_PREFIX_MAP and rest.isdigit() and len(rest) <= 2:
        return TATTOO_PREFIX_MAP[prefix] * 100 + int(rest)
    return None


# --------------------------------------------------------------------------
# Gross examination checklist
# --------------------------------------------------------------------------
#
# Two lists, because they answer different questions.
#
# GROSS_CHECKLIST is what a prosector scans by eye at the bench. It is
# deliberately coarse: paired organs are one entry with the side recorded in
# the note, and structures that cannot be judged grossly in a mouse (pituitary,
# nasal cavity, spinal cord) are left out. Anything unexpected goes under
# "Other site not listed" or straight into a gross finding, which accepts any
# organ name.
#
# HISTOPATH_ORGANS is the fine-grained list used when a diagnosis is made down
# the microscope, where the distinction between a left and right Harderian
# gland, or between cecum and colon, does matter.

# (group, organ, sex restriction or None)
GROSS_CHECKLIST: list[tuple[str, str, str | None]] = [
    ("Body surface and musculoskeletal", "Skin and subcutis", None),
    ("Body surface and musculoskeletal", "Mammary gland", None),
    ("Body surface and musculoskeletal", "Preputial / clitoral gland", None),
    ("Body surface and musculoskeletal", "Skeletal muscle", None),
    ("Body surface and musculoskeletal", "Bone and joints", None),
    ("Body surface and musculoskeletal", "Sternum (marrow pallor)", None),

    ("Thoracic", "Heart", None),
    ("Thoracic", "Lung", None),
    ("Thoracic", "Thymus", None),

    ("Abdominal", "Liver and gallbladder", None),
    ("Abdominal", "Spleen", None),
    ("Abdominal", "Stomach", None),
    ("Abdominal", "Intestine", None),
    ("Abdominal", "Pancreas", None),
    ("Abdominal", "Kidney", None),

    ("Urogenital", "Urinary bladder", None),
    ("Urogenital", "Ovary", "Female"),
    ("Urogenital", "Uterus, cervix and vagina", "Female"),
    ("Urogenital", "Testis", "Male"),
    ("Urogenital", "Epididymis", "Male"),
    ("Urogenital", "Accessory sex glands", "Male"),

    ("Endocrine and lymphoid", "Adrenal", None),
    ("Endocrine and lymphoid", "Thyroid", None),
    ("Endocrine and lymphoid", "Lymph nodes", None),

    ("Head and nervous", "Brain", None),
    ("Head and nervous", "Eye", None),
    ("Head and nervous", "Harderian gland", None),
    ("Head and nervous", "Oral cavity, tongue and salivary gland", None),
    ("Head and nervous", "Ear", None),

    ("Other", "Body cavities (effusion, adhesions)", None),
    ("Other", "Other site not listed", None),
]

LATERAL_ORGANS = {
    "Kidney", "Ovary", "Testis", "Eye", "Adrenal", "Harderian gland",
    "Epididymis", "Lymph nodes",
}

# (organ system, organ, sex restriction or None) - for microscopic diagnoses.
HISTOPATH_ORGANS: list[tuple[str, str, str | None]] = [
    ("Integument", "Skin and subcutis", None),
    ("Integument", "Mammary gland", None),
    ("Integument", "Preputial / clitoral gland", None),
    ("Musculoskeletal", "Skeletal muscle", None),
    ("Musculoskeletal", "Sternum", None),
    ("Musculoskeletal", "Bone marrow", None),
    ("Musculoskeletal", "Hindlimb and joints", None),
    ("Musculoskeletal", "Vertebrae / spine", None),
    ("Cardiovascular", "Heart", None),
    ("Cardiovascular", "Great vessels", None),
    ("Respiratory", "Nasal cavity", None),
    ("Respiratory", "Larynx and trachea", None),
    ("Respiratory", "Lung", None),
    ("Digestive", "Oral cavity and tongue", None),
    ("Digestive", "Salivary gland", None),
    ("Digestive", "Esophagus", None),
    ("Digestive", "Stomach (glandular and squamous)", None),
    ("Digestive", "Small intestine", None),
    ("Digestive", "Cecum", None),
    ("Digestive", "Colon", None),
    ("Digestive", "Liver", None),
    ("Digestive", "Gallbladder", None),
    ("Digestive", "Pancreas", None),
    ("Urinary", "Kidney", None),
    ("Urinary", "Urinary bladder", None),
    ("Reproductive", "Ovary", "Female"),
    ("Reproductive", "Uterus", "Female"),
    ("Reproductive", "Cervix and vagina", "Female"),
    ("Reproductive", "Testis", "Male"),
    ("Reproductive", "Epididymis", "Male"),
    ("Reproductive", "Seminal vesicle", "Male"),
    ("Reproductive", "Prostate", "Male"),
    ("Endocrine", "Adrenal", None),
    ("Endocrine", "Thyroid", None),
    ("Endocrine", "Parathyroid", None),
    ("Endocrine", "Pituitary", None),
    ("Hematopoietic and lymphoid", "Spleen", None),
    ("Hematopoietic and lymphoid", "Thymus", None),
    ("Hematopoietic and lymphoid", "Mandibular / submandibular lymph node", None),
    ("Hematopoietic and lymphoid", "Mesenteric lymph node", None),
    ("Hematopoietic and lymphoid", "Other lymph node", None),
    ("Nervous", "Brain", None),
    ("Nervous", "Spinal cord", None),
    ("Nervous", "Peripheral nerve", None),
    ("Special senses", "Eye", None),
    ("Special senses", "Harderian gland", None),
    ("Special senses", "Ear and ear canal", None),
    ("Body cavities", "Peritoneum", None),
    ("Body cavities", "Pleura", None),
    ("Body cavities", "Pericardium", None),
]


def organ_checklist_for(sex: str) -> list[tuple[str, str]]:
    """The coarse gross checklist for one sex, in examination order."""
    return [(grp, organ) for grp, organ, restrict in GROSS_CHECKLIST
            if not restrict or restrict == sex]


def histopath_organs_for(sex: str | None = None) -> list[str]:
    """Organ names available when recording a microscopic diagnosis."""
    return [organ for _, organ, restrict in HISTOPATH_ORGANS
            if not sex or not restrict or restrict == sex]


# Kept for the gross finding form, which also accepts any typed organ name.
GROSS_ORGAN_GROUPS = sorted({grp for grp, _, _ in GROSS_CHECKLIST})

ORGAN_SYSTEMS = sorted({system for system, _, _ in HISTOPATH_ORGANS})

ALL_ORGANS = sorted({organ for _, organ, _ in HISTOPATH_ORGANS})


# --------------------------------------------------------------------------
# Sample templates
# --------------------------------------------------------------------------
#
# Each entry becomes one row on the necropsy sample checklist. ``order``
# follows the SOP so the list on screen matches the order of the dissection.


def _gonad(sex: str, side: str) -> str:
    organ = "Ovary" if sex == "Female" else "Testis"
    return f"{organ}, {side}"


def sample_template(
    sex: str,
    *,
    satellite: bool = False,
    cardiovascular: bool = False,
) -> list[dict[str, Any]]:
    """Build the required sample set for one animal.

    ``satellite`` adds the Attachment B frozen tissue and hindlimb set, which
    is collected from ten mice per group. ``cardiovascular`` adds the heart
    sections for the optional echocardiography deliverable.
    """
    rows: list[dict[str, Any]] = []
    order = 0

    def add(**kwargs: Any) -> None:
        nonlocal order
        order += 10
        kwargs.setdefault("protocol_set", "all mice")
        kwargs.setdefault("destination", "local histopathology")
        kwargs.setdefault("laterality", "")
        kwargs.setdefault("required", True)
        kwargs.setdefault("notes", "")
        kwargs["sort_order"] = order
        rows.append(kwargs)

    # --- Every mouse: SOP day 1 ---------------------------------------
    add(
        sample_type="tail snip",
        tissue="Tail snip",
        preservation="none",
        destination="genomics / future studies",
        notes="Normal DNA source. Clean instruments between mice.",
    )

    # BTSC standard paraffin blocks, Attachment B.
    add(
        sample_type="FFPE cassette",
        tissue="Block 1 - colon, heart, kidney, liver",
        preservation="NBF (10% neutral buffered formalin)",
        destination="BTSC",
        notes="BTSC standard block 1.",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Block 2 - coronal head sections (Harderian gland, eye, hippocampus, cerebellum)",
        preservation="Formical-4 (decalcification)",
        destination="BTSC",
        notes="Head decalcified 48 h in Formical-4, then five coronal sections.",
    )
    add(
        sample_type="FFPE cassette",
        tissue=f"Block 3 - lung, thyroid, {'ovary' if sex == 'Female' else 'testis'}",
        preservation="NBF (10% neutral buffered formalin)",
        destination="BTSC",
        notes="BTSC standard block 3." + ("" if sex == "Female" else f" {GONAD_ASSUMPTION_NOTE}"),
    )

    # SOP tissues that are fixed for every mouse.
    add(
        sample_type="FFPE cassette",
        tissue="Sternum",
        preservation="NBF (10% neutral buffered formalin)",
        notes="If pale or abnormal, transfer to Formical-4 and label with mouse number only.",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Mandibular and sublingual lymph node chain + left mammary gland",
        preservation="NBF (10% neutral buffered formalin)",
        notes='Cassette labelled "M and S" per SOP.',
    )
    add(
        sample_type="FFPE cassette",
        tissue="Pluck (tongue, trachea, esophagus, heart, lungs, thyroid)",
        preservation="NBF (10% neutral buffered formalin)",
        notes="Infuse lungs with 1.5-2 mL formalin through the trachea before fixation.",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Spleen",
        preservation="NBF (10% neutral buffered formalin)",
        notes="Longitudinal section if enlarged.",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Kidney with adrenal, left",
        laterality="left",
        preservation="NBF (10% neutral buffered formalin)",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Kidney with adrenal, right",
        laterality="right",
        preservation="NBF (10% neutral buffered formalin)",
        notes="Knick caudal pole with scissors to distinguish from left.",
    )
    repro = (
        "Reproductive tract (uterus, ovaries, bladder)"
        if sex == "Female"
        else "Reproductive tract (testes, epididymis, vas deferens, seminal vesicles, bladder, prostate)"
    )
    add(
        sample_type="FFPE cassette",
        tissue=repro,
        preservation="NBF (10% neutral buffered formalin)",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Gastrointestinal tract (stomach glandular and squamous, intestine, cecum, colon)",
        preservation="NBF (10% neutral buffered formalin)",
        notes="Stretch gently and infuse with a total of 1 mL formalin at multiple points.",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Liver (median lobe with gallbladder, plus lateral lobe)",
        preservation="NBF (10% neutral buffered formalin)",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Head / skull with brain",
        preservation="Formical-4 (decalcification)",
        notes="Remove skin and ears first. Decalcify 48 h, then five coronal sections.",
    )
    add(
        sample_type="FFPE cassette",
        tissue="Hindlimb, right",
        laterality="right",
        preservation="NBF (10% neutral buffered formalin)",
        notes="Toe to hip joint with bone scissors. Use Formical-4 if abnormal.",
    )

    # --- Attachment B satellite set ------------------------------------
    if satellite:
        frozen = [
            ("Blood (cardiac puncture)", "", "blood"),
            ("Eye, left (excised)", "left", "frozen tissue"),
            ("Colon (5 mm, mid-colon)", "", "frozen tissue"),
            ("Heart (half, longitudinal)", "", "frozen tissue"),
            ("Kidney, left", "left", "frozen tissue"),
            ("Liver, left lobe", "left", "frozen tissue"),
            ("Lung, left lobe", "left", "frozen tissue"),
            ("Spleen (half, longitudinal)", "", "frozen tissue"),
            (_gonad(sex, "left"), "left", "frozen tissue"),
        ]
        for tissue, side, stype in frozen:
            add(
                sample_type=stype,
                tissue=tissue,
                laterality=side,
                preservation="snap frozen (LN2)",
                protocol_set="satellite (Attachment B)",
                destination="BTSC",
                notes=(
                    "If a tumour affects the paired organ, snap freeze the normal side instead."
                ),
            )

        fixed = [
            ("Colon", ""),
            ("Heart (half, longitudinal)", ""),
            ("Kidney, right", "right"),
            ("Liver, median lobe", ""),
            ("Lung, right lobes", "right"),
            ("Spleen (half, longitudinal)", ""),
            (_gonad(sex, "right"), "right"),
        ]
        for tissue, side in fixed:
            add(
                sample_type="FFPE cassette",
                tissue=f"{tissue} (Attachment B fixed set)",
                laterality=side,
                preservation="NBF (10% neutral buffered formalin)",
                protocol_set="satellite (Attachment B)",
                destination="BTSC",
            )

        for side in ("left", "right"):
            add(
                sample_type="hindlimb",
                tissue=f"Hindlimb, {side} (Attachment B)",
                laterality=side,
                preservation="NBF (10% neutral buffered formalin)",
                protocol_set="satellite (Attachment B)",
                destination="BTSC",
                notes="Preserve as specified in Attachment B.",
            )

    # --- Cardiovascular option -----------------------------------------
    if cardiovascular:
        add(
            sample_type="FFPE cassette",
            tissue="Left ventricular free wall, transverse",
            preservation="NBF (10% neutral buffered formalin)",
            protocol_set="cardiovascular",
            notes="Oriented for cardiomyocyte cross-sectional area. Masson trichrome.",
        )
        add(
            sample_type="FFPE cassette",
            tissue="Left ventricular free wall, longitudinal",
            preservation="NBF (10% neutral buffered formalin)",
            protocol_set="cardiovascular",
        )
        add(
            sample_type="FFPE cassette",
            tissue="Right ventricular free wall, transverse",
            preservation="NBF (10% neutral buffered formalin)",
            protocol_set="cardiovascular",
        )
        add(
            sample_type="frozen tissue",
            tissue="Left ventricle, frozen",
            preservation="snap frozen (LN2)",
            protocol_set="cardiovascular",
            destination="BTSC",
            notes="Indexed to echo and histopathology data for this animal.",
        )

    return rows


# Conditional samples offered on the necropsy form when the prosector flags a
# lesion. These are added on demand rather than pre-generated.
CONDITIONAL_SAMPLES: list[dict[str, Any]] = [
    {
        "trigger": "Suspected lymphoma or leukemia (euthanized mouse)",
        "samples": [
            {
                "sample_type": "blood smear",
                "tissue": "Peripheral blood smear",
                "preservation": "air dried",
                "notes": "Cardiac blood, 27 G or larger. Stain next day with Hema 3.",
            }
        ],
    },
    {
        "trigger": "Large spleen or thymic tumor",
        "samples": [
            {
                "sample_type": "RNAlater",
                "tissue": "Spleen or thymic tumor, RNA",
                "preservation": "RNAlater",
                "notes": "Room temperature overnight, then -20 C.",
            },
            {
                "sample_type": "frozen tissue",
                "tissue": "Spleen or thymic tumor, DNA",
                "preservation": "snap frozen (LN2)",
                "notes": "Directly into -20 C freezer box.",
            },
            {
                "sample_type": "cryopreserved cells",
                "tissue": "Spleen or thymic tumor, cryopreserved (euthanized mouse only)",
                "preservation": "cryopreservation media",
                "notes": "Finely dice, two cryovials, -20 C then -80 C after ~2 days.",
            },
        ],
    },
    {
        "trigger": "Liver tumor",
        "samples": [
            {
                "sample_type": "RNAlater",
                "tissue": "Liver tumor, RNA",
                "preservation": "RNAlater",
            },
            {
                "sample_type": "frozen tissue",
                "tissue": "Liver tumor, DNA",
                "preservation": "snap frozen (LN2)",
            },
        ],
    },
    {
        "trigger": "Other gross mass",
        "samples": [
            {
                "sample_type": "FFPE cassette",
                "tissue": "Mass with adjacent normal tissue",
                "preservation": "NBF (10% neutral buffered formalin)",
                "notes": "Section of mass including the junction with normal tissue.",
            },
            {
                "sample_type": "RNAlater",
                "tissue": "Mass, RNAlater aliquot",
                "preservation": "RNAlater",
                "notes": "Only when tumour material remains after paraffin embedding.",
            },
        ],
    },
]

# Standard BTSC block layout used when generating blocks for an animal.
STANDARD_BLOCKS = [
    (1, "Colon, heart, kidney, liver", False),
    (2, "Coronal head sections - Harderian gland, eye, hippocampus, cerebellum", True),
    (3, "Lung, thyroid, gonad", False),
]

CASSETTE_BUDGET_NOTE = (
    "Budget allows an average of three cassettes per mouse. A fourth is "
    "acceptable if other mice average it out."
)
