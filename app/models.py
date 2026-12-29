"""Database models for the NASA GCR mouse necropsy and pathology application.

Design notes
------------
Controlled terms (sex, status, preservation method and so on) are stored as
plain strings rather than database enums. Over a multi-year study the
vocabulary always grows, and a pathologist should be able to add a term
without a schema migration. The allowed values live in ``protocol.py``.

``Animal.mouse_id`` is nullable on purpose. The source spreadsheet contains a
female that was found dead before a tattoo was read, and losing that record
would quietly change the denominator in a survival analysis.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# People and provenance
# --------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    # admin | pathologist | technician | viewer
    role: Mapped[str] = mapped_column(String(32), default="technician")
    site: Mapped[str] = mapped_column(String(80), default="")
    initials: Mapped[str] = mapped_column(String(8), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def display_name(self) -> str:
        return self.full_name or self.username

    def can_edit(self) -> bool:
        return self.role in ("admin", "pathologist", "technician")

    def can_diagnose(self) -> bool:
        return self.role in ("admin", "pathologist")

    def is_admin(self) -> bool:
        return self.role == "admin"


class AuditLog(Base):
    """Append-only record of every change, for the data management plan."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    username: Mapped[str] = mapped_column(String(64), default="")
    action: Mapped[str] = mapped_column(String(32))  # create | update | delete | login | import
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    summary: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = (Index("ix_audit_entity", "entity", "entity_id"),)


# --------------------------------------------------------------------------
# Study structure
# --------------------------------------------------------------------------


class Cohort(Base):
    """A shipment or site group, e.g. the BNL/NSRL animals or the CSU LDR animals."""

    __tablename__ = "cohorts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    facility: Mapped[str] = mapped_column(String(80), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    animals: Mapped[list["Animal"]] = relationship(back_populates="cohort")


class RadiationGroup(Base):
    __tablename__ = "radiation_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)  # "GCR-45"
    label: Mapped[str] = mapped_column(String(160), default="")
    # gamma | GCRsim | Fe | neutron | control
    radiation_type: Mapped[str] = mapped_column(String(40), default="")
    dose_cgy: Mapped[float | None] = mapped_column(Float, nullable=True)
    # acute | fractionated | low dose rate | none
    dose_rate: Mapped[str] = mapped_column(String(40), default="acute")
    facility: Mapped[str] = mapped_column(String(80), default="")
    restraint_protocol: Mapped[str] = mapped_column(String(160), default="")
    is_control: Mapped[bool] = mapped_column(Boolean, default=False)
    target_n: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=100)

    animals: Mapped[list["Animal"]] = relationship(back_populates="group")

    @property
    def display(self) -> str:
        return self.label or self.code


class Animal(Base):
    __tablename__ = "animals"

    id: Mapped[int] = mapped_column(primary_key=True)
    mouse_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    tattoo: Mapped[str] = mapped_column(String(16), default="")  # as read on the tail
    sex: Mapped[str] = mapped_column(String(10), index=True)  # Male | Female
    cohort_id: Mapped[int | None] = mapped_column(ForeignKey("cohorts.id"), nullable=True)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("radiation_groups.id"), index=True, nullable=True
    )

    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    family: Mapped[str] = mapped_column(String(32), default="")
    generation: Mapped[str] = mapped_column(String(16), default="")
    coat: Mapped[str] = mapped_column(String(16), default="")
    ear_notch: Mapped[str] = mapped_column(String(16), default="")

    cage_card: Mapped[str] = mapped_column(String(32), default="", index=True)
    crate: Mapped[str] = mapped_column(String(16), default="")
    shipping_compartment: Mapped[str] = mapped_column(String(16), default="")
    current_room: Mapped[str] = mapped_column(String(80), default="")

    # alive | dead | euthanized | excluded | missing
    status: Mapped[str] = mapped_column(String(24), default="alive", index=True)
    death_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    # found dead | euthanized - moribund | euthanized - tumor burden |
    # euthanized - study endpoint | accident | other
    death_type: Mapped[str] = mapped_column(String(48), default="")
    death_notes: Mapped[str] = mapped_column(Text, default="")

    on_study: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    exclusion_reason: Mapped[str] = mapped_column(Text, default="")

    # Attachment B frozen-tissue subset and the optional echo subset.
    biobank_satellite: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    echo_subset: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    comments: Mapped[str] = mapped_column(Text, default="")
    source_row: Mapped[str] = mapped_column(String(64), default="")  # provenance of import
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    cohort: Mapped[Cohort | None] = relationship(back_populates="animals")
    group: Mapped[RadiationGroup | None] = relationship(back_populates="animals")
    irradiations: Mapped[list["Irradiation"]] = relationship(
        back_populates="animal", cascade="all, delete-orphan"
    )
    observations: Mapped[list["Observation"]] = relationship(
        back_populates="animal", cascade="all, delete-orphan",
        order_by="Observation.observed_on.desc()",
    )
    necropsy: Mapped["Necropsy | None"] = relationship(
        back_populates="animal", uselist=False, cascade="all, delete-orphan"
    )
    samples: Mapped[list["Sample"]] = relationship(
        back_populates="animal", cascade="all, delete-orphan"
    )
    blocks: Mapped[list["Block"]] = relationship(
        back_populates="animal", cascade="all, delete-orphan"
    )
    histopath: Mapped[list["HistopathFinding"]] = relationship(
        back_populates="animal", cascade="all, delete-orphan"
    )
    echo_exams: Mapped[list["EchoExam"]] = relationship(
        back_populates="animal", cascade="all, delete-orphan",
        order_by="EchoExam.exam_date",
    )

    __table_args__ = (
        UniqueConstraint("mouse_id", name="uq_animal_mouse_id"),
        Index("ix_animal_group_sex", "group_id", "sex"),
    )

    # -- derived values ----------------------------------------------------

    @property
    def label(self) -> str:
        if self.mouse_id is not None:
            return str(self.mouse_id)
        return f"[no ID #{self.id}]"

    @property
    def is_alive(self) -> bool:
        return self.status == "alive"

    def age_days(self, on: date | None = None) -> int | None:
        if not self.dob:
            return None
        reference = on or self.death_date or date.today()
        return (reference - self.dob).days

    @property
    def age_at_death_days(self) -> int | None:
        if not self.dob or not self.death_date:
            return None
        return (self.death_date - self.dob).days

    @property
    def current_age_days(self) -> int | None:
        return self.age_days()


class Irradiation(Base):
    """One exposure event. Fractionated GCRsim produces several rows per animal."""

    __tablename__ = "irradiations"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    exposure_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    facility: Mapped[str] = mapped_column(String(80), default="")
    radiation_type: Mapped[str] = mapped_column(String(40), default="")
    dose_cgy: Mapped[float | None] = mapped_column(Float, nullable=True)
    dose_rate_note: Mapped[str] = mapped_column(String(120), default="")
    fraction_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_fractions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    restraint: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    animal: Mapped[Animal] = relationship(back_populates="irradiations")


class Observation(Base):
    """Daily / periodic clinical monitoring."""

    __tablename__ = "observations"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    observed_on: Mapped[date] = mapped_column(Date, index=True)
    observer: Mapped[str] = mapped_column(String(64), default="")
    body_weight_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    body_condition_score: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1-5
    palpable_mass: Mapped[bool] = mapped_column(Boolean, default=False)
    mass_location: Mapped[str] = mapped_column(String(160), default="")
    mass_size_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    findings: Mapped[str] = mapped_column(Text, default="")
    # none | monitor | recheck | euthanize
    action: Mapped[str] = mapped_column(String(32), default="none")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="")

    animal: Mapped[Animal] = relationship(back_populates="observations")


# --------------------------------------------------------------------------
# Necropsy
# --------------------------------------------------------------------------


class Necropsy(Base):
    __tablename__ = "necropsies"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), unique=True, index=True)

    necropsy_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    prosector: Mapped[str] = mapped_column(String(120), default="")
    # euthanasia - CO2 | euthanasia - isoflurane | found dead | other
    euthanasia_method: Mapped[str] = mapped_column(String(64), default="")
    time_found_or_euthanized: Mapped[str] = mapped_column(String(16), default="")
    time_necropsy_start: Mapped[str] = mapped_column(String(16), default="")

    body_weight_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    body_condition_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # none | mild | moderate | marked
    autolysis: Mapped[str] = mapped_column(String(24), default="none")

    external_exam_normal: Mapped[bool] = mapped_column(Boolean, default=True)
    external_findings: Mapped[str] = mapped_column(Text, default="")

    # Protocol steps from the SOP, recorded as done / not done.
    tail_snip_taken: Mapped[bool] = mapped_column(Boolean, default=False)
    blood_smear_made: Mapped[bool] = mapped_column(Boolean, default=False)
    suspect_lymphoma_leukemia: Mapped[bool] = mapped_column(Boolean, default=False)
    lungs_infused: Mapped[bool] = mapped_column(Boolean, default=False)
    gi_infused: Mapped[bool] = mapped_column(Boolean, default=False)
    head_in_formical: Mapped[bool] = mapped_column(Boolean, default=False)
    head_decal_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    head_decal_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    brain_sectioned: Mapped[bool] = mapped_column(Boolean, default=False)
    carcass_disposition: Mapped[str] = mapped_column(String(80), default="")

    # Cardiovascular option: weights taken at necropsy.
    heart_weight_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_mass_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_mass_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    heart_sections_collected: Mapped[bool] = mapped_column(Boolean, default=False)

    gross_summary: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")

    # in progress | complete | trimmed | submitted | reviewed
    status: Mapped[str] = mapped_column(String(32), default="in progress", index=True)
    cassette_count: Mapped[int] = mapped_column(Integer, default=0)
    trimmed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    submitted_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    animal: Mapped[Animal] = relationship(back_populates="necropsy")
    gross_findings: Mapped[list["GrossFinding"]] = relationship(
        back_populates="necropsy", cascade="all, delete-orphan"
    )
    organ_exams: Mapped[list["OrganExam"]] = relationship(
        back_populates="necropsy", cascade="all, delete-orphan"
    )
    samples: Mapped[list["Sample"]] = relationship(
        back_populates="necropsy", cascade="all, delete-orphan"
    )
    photos: Mapped[list["Photo"]] = relationship(
        back_populates="necropsy", cascade="all, delete-orphan"
    )


class OrganExam(Base):
    """One row per organ on the gross checklist: examined, and normal or not."""

    __tablename__ = "organ_exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    necropsy_id: Mapped[int] = mapped_column(ForeignKey("necropsies.id"), index=True)
    organ_system: Mapped[str] = mapped_column(String(80), default="")
    organ: Mapped[str] = mapped_column(String(80))
    examined: Mapped[bool] = mapped_column(Boolean, default=False)
    # normal | abnormal | not examined | autolyzed | not present
    result: Mapped[str] = mapped_column(String(24), default="not examined")
    note: Mapped[str] = mapped_column(String(400), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=100)

    necropsy: Mapped[Necropsy] = relationship(back_populates="organ_exams")

    __table_args__ = (UniqueConstraint("necropsy_id", "organ", name="uq_organ_exam"),)


class GrossFinding(Base):
    __tablename__ = "gross_findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    necropsy_id: Mapped[int] = mapped_column(ForeignKey("necropsies.id"), index=True)
    organ_system: Mapped[str] = mapped_column(String(80), default="")
    organ: Mapped[str] = mapped_column(String(80), default="")
    finding: Mapped[str] = mapped_column(String(200), default="")  # mass, enlargement, pallor...
    laterality: Mapped[str] = mapped_column(String(24), default="")  # left | right | bilateral
    location_detail: Mapped[str] = mapped_column(String(200), default="")
    length_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    width_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    height_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    color: Mapped[str] = mapped_column(String(80), default="")
    consistency: Mapped[str] = mapped_column(String(80), default="")
    suspect_neoplasm: Mapped[bool] = mapped_column(Boolean, default=False)
    photographed: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    necropsy: Mapped[Necropsy] = relationship(back_populates="gross_findings")

    @property
    def dimensions(self) -> str:
        parts = [d for d in (self.length_mm, self.width_mm, self.height_mm) if d]
        return " x ".join(f"{p:g}" for p in parts) + " mm" if parts else ""


# --------------------------------------------------------------------------
# Samples, blocks and slides
# --------------------------------------------------------------------------


class Sample(Base):
    __tablename__ = "samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    necropsy_id: Mapped[int | None] = mapped_column(
        ForeignKey("necropsies.id"), index=True, nullable=True
    )

    # tail snip | FFPE cassette | frozen tissue | RNAlater | cryopreserved |
    # blood smear | blood | hindlimb | other
    sample_type: Mapped[str] = mapped_column(String(48), index=True)
    tissue: Mapped[str] = mapped_column(String(120))
    laterality: Mapped[str] = mapped_column(String(24), default="")
    # NBF | Formical-4 | RNAlater | snap frozen LN2 | cryopreservation media | air dried | none
    preservation: Mapped[str] = mapped_column(String(48), default="")
    # all mice | satellite (Attachment B) | lesion-driven | cardiovascular | ad hoc
    protocol_set: Mapped[str] = mapped_column(String(48), default="all mice", index=True)
    # BTSC | local histopathology | VTH | genomics | discretionary
    destination: Mapped[str] = mapped_column(String(48), default="")
    required: Mapped[bool] = mapped_column(Boolean, default=True)

    collected: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    collected_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    collected_by: Mapped[str] = mapped_column(String(64), default="")
    not_collected_reason: Mapped[str] = mapped_column(String(200), default="")

    container_label: Mapped[str] = mapped_column(String(80), default="")
    cassette_number: Mapped[str] = mapped_column(String(32), default="")

    # Filled in later on the batch location screen.
    freezer: Mapped[str] = mapped_column(String(80), default="")
    box: Mapped[str] = mapped_column(String(80), default="")
    position: Mapped[str] = mapped_column(String(32), default="")
    located_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    located_by: Mapped[str] = mapped_column(String(64), default="")
    shipped_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    shipped_to: Mapped[str] = mapped_column(String(120), default="")

    notes: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    animal: Mapped[Animal] = relationship(back_populates="samples")
    necropsy: Mapped[Necropsy | None] = relationship(back_populates="samples")

    @property
    def has_location(self) -> bool:
        return bool(self.freezer or self.box or self.position)

    @property
    def location_display(self) -> str:
        parts = [p for p in (self.freezer, self.box, self.position) if p]
        return " / ".join(parts)


class Block(Base):
    """A paraffin block. Blocks 1-3 are the BTSC standard set from Attachment B."""

    __tablename__ = "blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    sample_id: Mapped[int | None] = mapped_column(
        ForeignKey("samples.id", ondelete="SET NULL"), nullable=True
    )
    block_code: Mapped[str] = mapped_column(String(64), index=True)  # "1842-2"
    block_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tissues: Mapped[str] = mapped_column(Text, default="")  # comma separated
    # BTSC standard | lesion | cardiovascular | other
    block_set: Mapped[str] = mapped_column(String(48), default="BTSC standard")
    decalcified: Mapped[bool] = mapped_column(Boolean, default=False)
    embedded_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    storage_location: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    animal: Mapped[Animal] = relationship(back_populates="blocks")
    slides: Mapped[list["Slide"]] = relationship(
        back_populates="block", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("animal_id", "block_code", name="uq_block_code"),)


class Slide(Base):
    __tablename__ = "slides"

    id: Mapped[int] = mapped_column(primary_key=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id"), index=True)
    slide_code: Mapped[str] = mapped_column(String(64), default="")
    # H&E | Masson trichrome | IHC - CD45 | IHC - CD3 | ...
    stain: Mapped[str] = mapped_column(String(80), default="H&E")
    section_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cut_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    scanned: Mapped[bool] = mapped_column(Boolean, default=False)
    scan_reference: Mapped[str] = mapped_column(String(255), default="")
    # pending | read | needs recut
    status: Mapped[str] = mapped_column(String(32), default="pending")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    block: Mapped[Block] = relationship(back_populates="slides")


# --------------------------------------------------------------------------
# Histopathology
# --------------------------------------------------------------------------


class Diagnosis(Base):
    """Editable diagnosis vocabulary, seeded with INHAND / STP based terms."""

    __tablename__ = "diagnoses"

    id: Mapped[int] = mapped_column(primary_key=True)
    term: Mapped[str] = mapped_column(String(200), index=True)
    organ_system: Mapped[str] = mapped_column(String(80), default="")
    organ: Mapped[str] = mapped_column(String(80), default="", index=True)
    # neoplastic | non-neoplastic
    category: Mapped[str] = mapped_column(String(32), default="neoplastic", index=True)
    # benign | malignant | uncertain | not applicable
    malignancy: Mapped[str] = mapped_column(String(32), default="malignant")
    # solid | round cell | leukemia/lymphoma | not applicable
    tumor_class: Mapped[str] = mapped_column(String(32), default="solid", index=True)
    synonyms: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (UniqueConstraint("term", "organ", name="uq_diagnosis_term_organ"),)

    @property
    def display(self) -> str:
        return f"{self.organ} - {self.term}" if self.organ else self.term


class HistopathFinding(Base):
    __tablename__ = "histopath_findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    block_id: Mapped[int | None] = mapped_column(
        ForeignKey("blocks.id", ondelete="SET NULL"), nullable=True
    )
    slide_id: Mapped[int | None] = mapped_column(
        ForeignKey("slides.id", ondelete="SET NULL"), nullable=True
    )
    diagnosis_id: Mapped[int | None] = mapped_column(
        ForeignKey("diagnoses.id", ondelete="SET NULL"), index=True, nullable=True
    )

    organ: Mapped[str] = mapped_column(String(80), default="", index=True)
    # Free text fallback so a pathologist is never blocked by the pick list.
    diagnosis_text: Mapped[str] = mapped_column(String(240), default="")
    category: Mapped[str] = mapped_column(String(32), default="neoplastic")
    malignancy: Mapped[str] = mapped_column(String(32), default="")
    tumor_class: Mapped[str] = mapped_column(String(32), default="")
    # minimal | mild | moderate | marked | severe
    severity: Mapped[str] = mapped_column(String(32), default="")
    distribution: Mapped[str] = mapped_column(String(48), default="")
    laterality: Mapped[str] = mapped_column(String(24), default="")

    is_primary_tumor: Mapped[bool] = mapped_column(Boolean, default=False)
    is_metastasis: Mapped[bool] = mapped_column(Boolean, default=False)
    metastasis_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("histopath_findings.id", ondelete="SET NULL"), nullable=True
    )
    is_cause_of_death: Mapped[bool] = mapped_column(Boolean, default=False)
    micrometastasis: Mapped[bool] = mapped_column(Boolean, default=False)

    comment: Mapped[str] = mapped_column(Text, default="")
    diagnosed_by: Mapped[str] = mapped_column(String(64), default="")
    diagnosed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    animal: Mapped[Animal] = relationship(back_populates="histopath")
    diagnosis: Mapped[Diagnosis | None] = relationship()
    block: Mapped[Block | None] = relationship()

    @property
    def display_term(self) -> str:
        if self.diagnosis is not None:
            return self.diagnosis.term
        return self.diagnosis_text or "(unspecified)"


class LungMetastasisCheck(Base):
    """Scope requires lung fields be examined in every solid-tumor mouse."""

    __tablename__ = "lung_met_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(
        ForeignKey("animals.id", ondelete="CASCADE"), unique=True, index=True
    )
    examined: Mapped[bool] = mapped_column(Boolean, default=False)
    micrometastases_present: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    foci_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_tumor: Mapped[str] = mapped_column(String(200), default="")
    examined_by: Mapped[str] = mapped_column(String(64), default="")
    examined_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class IHCResult(Base):
    __tablename__ = "ihc_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(
        ForeignKey("animals.id", ondelete="CASCADE"), index=True
    )
    block_id: Mapped[int | None] = mapped_column(
        ForeignKey("blocks.id", ondelete="SET NULL"), nullable=True
    )
    finding_id: Mapped[int | None] = mapped_column(
        ForeignKey("histopath_findings.id", ondelete="SET NULL"), nullable=True
    )
    marker: Mapped[str] = mapped_column(String(32), index=True)  # CD45, CD3, B220, Iba1, MPO
    # positive | negative | equivocal | not done
    result: Mapped[str] = mapped_column(String(24), default="not done")
    intensity: Mapped[str] = mapped_column(String(24), default="")  # weak | moderate | strong
    percent_positive: Mapped[float | None] = mapped_column(Float, nullable=True)
    tma_id: Mapped[int | None] = mapped_column(ForeignKey("tmas.id"), nullable=True)
    tma_core: Mapped[str] = mapped_column(String(24), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    read_by: Mapped[str] = mapped_column(String(64), default="")
    read_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (UniqueConstraint("animal_id", "block_id", "marker", name="uq_ihc"),)


class TMA(Base):
    __tablename__ = "tmas"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    columns: Mapped[int | None] = mapped_column(Integer, nullable=True)
    constructed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    cores: Mapped[list["TMACore"]] = relationship(
        back_populates="tma", cascade="all, delete-orphan"
    )


class TMACore(Base):
    __tablename__ = "tma_cores"

    id: Mapped[int] = mapped_column(primary_key=True)
    tma_id: Mapped[int] = mapped_column(
        ForeignKey("tmas.id", ondelete="CASCADE"), index=True
    )
    animal_id: Mapped[int | None] = mapped_column(
        ForeignKey("animals.id", ondelete="CASCADE"), nullable=True
    )
    block_id: Mapped[int | None] = mapped_column(
        ForeignKey("blocks.id", ondelete="SET NULL"), nullable=True
    )
    core_position: Mapped[str] = mapped_column(String(24))  # "A1"
    tissue: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(String(240), default="")

    tma: Mapped[TMA] = relationship(back_populates="cores")

    __table_args__ = (UniqueConstraint("tma_id", "core_position", name="uq_tma_core"),)


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    necropsy_id: Mapped[int | None] = mapped_column(
        ForeignKey("necropsies.id"), index=True, nullable=True
    )
    gross_finding_id: Mapped[int | None] = mapped_column(
        ForeignKey("gross_findings.id", ondelete="SET NULL"), nullable=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    original_name: Mapped[str] = mapped_column(String(255), default="")
    caption: Mapped[str] = mapped_column(String(400), default="")
    content_type: Mapped[str] = mapped_column(String(80), default="")
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(64), default="")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    necropsy: Mapped[Necropsy | None] = relationship(back_populates="photos")


# --------------------------------------------------------------------------
# Echocardiography (optional cardiovascular deliverable)
# --------------------------------------------------------------------------


class EchoExam(Base):
    __tablename__ = "echo_exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"), index=True)
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    # baseline | 100 days post-IR | 200 days post-IR | 400 days post-IR | 800 days of age
    timepoint: Mapped[str] = mapped_column(String(48), index=True)
    operator: Mapped[str] = mapped_column(String(120), default="")
    body_weight_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    heart_rate_bpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    isoflurane_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    body_temp_c: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- 2D / M-mode direct measurements (mm) ---
    lvidd: Mapped[float | None] = mapped_column(Float, nullable=True)
    lvids: Mapped[float | None] = mapped_column(Float, nullable=True)
    lvpwtd: Mapped[float | None] = mapped_column(Float, nullable=True)
    lvpwts: Mapped[float | None] = mapped_column(Float, nullable=True)
    rvidd: Mapped[float | None] = mapped_column(Float, nullable=True)
    rvids: Mapped[float | None] = mapped_column(Float, nullable=True)
    rvpwtd: Mapped[float | None] = mapped_column(Float, nullable=True)
    rvpwts: Mapped[float | None] = mapped_column(Float, nullable=True)
    swtd: Mapped[float | None] = mapped_column(Float, nullable=True)
    swts: Mapped[float | None] = mapped_column(Float, nullable=True)
    aortic_root_mm: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- Pulse-wave Doppler (mm/s unless noted) ---
    mv_e: Mapped[float | None] = mapped_column(Float, nullable=True)
    mv_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    tv_e: Mapped[float | None] = mapped_column(Float, nullable=True)
    tv_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    ivrt_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    ivct_ms: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- Tissue Doppler ---
    lv_endo_vs: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_endo_vd: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_epi_vs: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_epi_vd: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_endo_vs: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_endo_vd: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_epi_vs: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_epi_vd: Mapped[float | None] = mapped_column(Float, nullable=True)
    mv_e_prime: Mapped[float | None] = mapped_column(Float, nullable=True)
    mv_a_prime: Mapped[float | None] = mapped_column(Float, nullable=True)
    tv_e_prime: Mapped[float | None] = mapped_column(Float, nullable=True)
    tv_a_prime: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- Outflow ---
    av_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    av_vti: Mapped[float | None] = mapped_column(Float, nullable=True)
    av_at_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    av_et_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    pa_v: Mapped[float | None] = mapped_column(Float, nullable=True)
    pa_vti: Mapped[float | None] = mapped_column(Float, nullable=True)
    pa_at_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    pa_et_ms: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- Calculated, recomputed on every save ---
    lv_fs: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_fs: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_ef: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_ef: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_edv_ul: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_esv_ul: Mapped[float | None] = mapped_column(Float, nullable=True)
    stroke_volume_ul: Mapped[float | None] = mapped_column(Float, nullable=True)
    cardiac_output_ml_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_ea: Mapped[float | None] = mapped_column(Float, nullable=True)
    lv_ea_prime: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_ea: Mapped[float | None] = mapped_column(Float, nullable=True)
    rv_ea_prime: Mapped[float | None] = mapped_column(Float, nullable=True)
    av_at_et: Mapped[float | None] = mapped_column(Float, nullable=True)
    pa_at_et: Mapped[float | None] = mapped_column(Float, nullable=True)
    tei_index: Mapped[float | None] = mapped_column(Float, nullable=True)

    quality: Mapped[str] = mapped_column(String(32), default="")  # good | fair | poor
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    animal: Mapped[Animal] = relationship(back_populates="echo_exams")

    __table_args__ = (UniqueConstraint("animal_id", "timepoint", name="uq_echo_timepoint"),)

    def recalculate(self) -> None:
        """Derive the calculated indices from the direct measurements."""
        from .echo_calc import compute_indices

        compute_indices(self)


class Setting(Base):
    """Small key/value store for things the admin can change in the browser."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
