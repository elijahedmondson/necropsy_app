"""Derived echocardiography indices.

All linear measurements are entered in millimetres and all times in
milliseconds, matching the Vevo report. Conversions to centimetres happen here
so the person entering data never has to think about units.

A caution on RV ejection fraction: the Teichholz cube formula assumes an
ellipsoid ventricle, which the right ventricle is not. The scope of work asks
for RV-EF, so it is calculated, but it is labelled throughout the application
as a geometry-dependent estimate. RV fractional shortening and the tricuspid
E/A ratio are the more defensible right-heart numbers.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .models import EchoExam


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return round(numerator / denominator, 4)


def _teichholz_volume_ul(diameter_mm: float | None) -> float | None:
    """Teichholz volume in microlitres from a diameter in millimetres."""
    if not diameter_mm or diameter_mm <= 0:
        return None
    d_cm = diameter_mm / 10.0
    volume_ml = (7.0 * d_cm**3) / (2.4 + d_cm)
    return round(volume_ml * 1000.0, 2)


def _fractional_shortening(dia: float | None, sys: float | None) -> float | None:
    if not dia or dia <= 0 or sys is None:
        return None
    return round((dia - sys) / dia * 100.0, 2)


def _ejection_fraction(edv: float | None, esv: float | None) -> float | None:
    if not edv or edv <= 0 or esv is None:
        return None
    return round((edv - esv) / edv * 100.0, 2)


def compute_indices(exam: "EchoExam") -> None:
    """Recalculate every derived field on ``exam`` in place."""

    exam.lv_fs = _fractional_shortening(exam.lvidd, exam.lvids)
    exam.rv_fs = _fractional_shortening(exam.rvidd, exam.rvids)

    exam.lv_edv_ul = _teichholz_volume_ul(exam.lvidd)
    exam.lv_esv_ul = _teichholz_volume_ul(exam.lvids)
    exam.lv_ef = _ejection_fraction(exam.lv_edv_ul, exam.lv_esv_ul)

    rv_edv = _teichholz_volume_ul(exam.rvidd)
    rv_esv = _teichholz_volume_ul(exam.rvids)
    exam.rv_ef = _ejection_fraction(rv_edv, rv_esv)

    # Stroke volume from the aortic outflow tract, preferred over the
    # M-mode volume difference when a clean VTI is available.
    if exam.aortic_root_mm and exam.av_vti:
        radius_cm = (exam.aortic_root_mm / 10.0) / 2.0
        vti_cm = exam.av_vti / 10.0
        sv_ml = math.pi * radius_cm**2 * vti_cm
        exam.stroke_volume_ul = round(sv_ml * 1000.0, 2)
    elif exam.lv_edv_ul is not None and exam.lv_esv_ul is not None:
        exam.stroke_volume_ul = round(exam.lv_edv_ul - exam.lv_esv_ul, 2)
    else:
        exam.stroke_volume_ul = None

    if exam.stroke_volume_ul is not None and exam.heart_rate_bpm:
        exam.cardiac_output_ml_min = round(
            exam.stroke_volume_ul / 1000.0 * exam.heart_rate_bpm, 3
        )
    else:
        exam.cardiac_output_ml_min = None

    exam.lv_ea = _ratio(exam.mv_e, exam.mv_a)
    exam.lv_ea_prime = _ratio(exam.mv_e_prime, exam.mv_a_prime)
    exam.rv_ea = _ratio(exam.tv_e, exam.tv_a)
    exam.rv_ea_prime = _ratio(exam.tv_e_prime, exam.tv_a_prime)

    exam.av_at_et = _ratio(exam.av_at_ms, exam.av_et_ms)
    exam.pa_at_et = _ratio(exam.pa_at_ms, exam.pa_et_ms)

    if exam.ivrt_ms is not None and exam.ivct_ms is not None and exam.av_et_ms:
        exam.tei_index = round((exam.ivrt_ms + exam.ivct_ms) / exam.av_et_ms, 4)
    else:
        exam.tei_index = None


# Field groups drive both the entry form and the CSV export, so the two can
# never drift apart.
DIRECT_FIELD_GROUPS: list[tuple[str, list[tuple[str, str, str]]]] = [
    (
        "Exam conditions",
        [
            ("body_weight_g", "Body weight", "g"),
            ("heart_rate_bpm", "Heart rate", "bpm"),
            ("isoflurane_pct", "Isoflurane", "%"),
            ("body_temp_c", "Body temperature", "degC"),
        ],
    ),
    (
        "2D and M-mode (left ventricle)",
        [
            ("lvidd", "LV internal diameter, diastole (LVIDd)", "mm"),
            ("lvids", "LV internal diameter, systole (LVIDs)", "mm"),
            ("lvpwtd", "LV posterior wall thickness, diastole (LVPWTd)", "mm"),
            ("lvpwts", "LV posterior wall thickness, systole (LVPWTs)", "mm"),
        ],
    ),
    (
        "2D and M-mode (right ventricle and septum)",
        [
            ("rvidd", "RV internal diameter, diastole (RVIDd)", "mm"),
            ("rvids", "RV internal diameter, systole (RVIDs)", "mm"),
            ("rvpwtd", "RV posterior wall thickness, diastole (RVPWTd)", "mm"),
            ("rvpwts", "RV posterior wall thickness, systole (RVPWTs)", "mm"),
            ("swtd", "Septal wall thickness, diastole (SWTd)", "mm"),
            ("swts", "Septal wall thickness, systole (SWTs)", "mm"),
            ("aortic_root_mm", "Aortic root diameter", "mm"),
        ],
    ),
    (
        "Pulse-wave Doppler, filling",
        [
            ("mv_e", "Mitral early filling velocity (E)", "mm/s"),
            ("mv_a", "Mitral late filling velocity (A)", "mm/s"),
            ("tv_e", "Tricuspid early filling velocity (E)", "mm/s"),
            ("tv_a", "Tricuspid late filling velocity (A)", "mm/s"),
            ("ivrt_ms", "Isovolumetric relaxation time (IVRT)", "ms"),
            ("ivct_ms", "Isovolumetric contraction time (IVCT)", "ms"),
        ],
    ),
    (
        "Tissue Doppler",
        [
            ("lv_endo_vs", "LV endocardial velocity, systole (LVEndoVs)", "mm/s"),
            ("lv_endo_vd", "LV endocardial velocity, diastole (LVEndoVd)", "mm/s"),
            ("lv_epi_vs", "LV epicardial velocity, systole (LVEpiVs)", "mm/s"),
            ("lv_epi_vd", "LV epicardial velocity, diastole (LVEpiVd)", "mm/s"),
            ("rv_endo_vs", "RV endocardial velocity, systole (RVEndoVs)", "mm/s"),
            ("rv_endo_vd", "RV endocardial velocity, diastole (RVEndoVd)", "mm/s"),
            ("rv_epi_vs", "RV epicardial velocity, systole (RVEpiVs)", "mm/s"),
            ("rv_epi_vd", "RV epicardial velocity, diastole (RVEpiVd)", "mm/s"),
            ("mv_e_prime", "Mitral annulus early velocity (MV E')", "mm/s"),
            ("mv_a_prime", "Mitral annulus late velocity (MV A')", "mm/s"),
            ("tv_e_prime", "Tricuspid annulus early velocity (TV E')", "mm/s"),
            ("tv_a_prime", "Tricuspid annulus late velocity (TV A')", "mm/s"),
        ],
    ),
    (
        "Outflow",
        [
            ("av_v", "Aortic outflow velocity (AV)", "mm/s"),
            ("av_vti", "Aortic velocity time integral (A VTI)", "mm"),
            ("av_at_ms", "Aortic acceleration time (A AT)", "ms"),
            ("av_et_ms", "Aortic ejection time (A ET)", "ms"),
            ("pa_v", "Pulmonary outflow velocity (PA-V)", "mm/s"),
            ("pa_vti", "Pulmonary velocity time integral (PA-VTI)", "mm"),
            ("pa_at_ms", "Pulmonary acceleration time (PA-AT)", "ms"),
            ("pa_et_ms", "Pulmonary ejection time (PA-ET)", "ms"),
        ],
    ),
]

# (field, label, unit, highlighted-in-scope-of-work)
CALCULATED_FIELDS: list[tuple[str, str, str, bool]] = [
    ("lv_fs", "LV fractional shortening (LV-FS)", "%", True),
    ("rv_fs", "RV fractional shortening (RV-FS)", "%", False),
    ("lv_ef", "LV ejection fraction (LV-EF)", "%", True),
    ("rv_ef", "RV ejection fraction (RV-EF, geometry-dependent estimate)", "%", True),
    ("lv_edv_ul", "LV end-diastolic volume", "uL", False),
    ("lv_esv_ul", "LV end-systolic volume", "uL", False),
    ("stroke_volume_ul", "Stroke volume", "uL", False),
    ("cardiac_output_ml_min", "Cardiac output (CO)", "mL/min", False),
    ("lv_ea", "LV diastolic index (LV E/A)", "", True),
    ("lv_ea_prime", "LV tissue Doppler index (LV E'/A')", "", False),
    ("rv_ea", "RV diastolic index (RV E/A)", "", True),
    ("rv_ea_prime", "RV tissue Doppler index (RV E'/A')", "", False),
    ("av_at_et", "Aortic outflow resistance index (A AT/ET)", "", True),
    ("pa_at_et", "PA outflow resistance index (PA AT/ET)", "", True),
    ("tei_index", "Myocardial performance index (Tei)", "", True),
]

ALL_DIRECT_FIELDS = [f for _, fields in DIRECT_FIELD_GROUPS for f, _, _ in fields]
