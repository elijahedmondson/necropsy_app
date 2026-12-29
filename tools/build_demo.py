"""Build the public demonstration site in docs/, for GitHub Pages.

    py tools/build_demo.py

Renders the application's own templates against a synthetic cohort, so the
site shows the real interface rather than a mock-up, with no study data in it.
Writes two files:

    docs/index.html        project landing page
    docs/walkthrough.html  the interface, searchable, one file

Re-run after changing a template so the site does not drift from the code.
"""
from __future__ import annotations

import datetime
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT))

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader  # noqa: E402

from app import protocol as P  # noqa: E402
from app.echo_calc import CALCULATED_FIELDS, DIRECT_FIELD_GROUPS  # noqa: E402
from app.vocabulary import SEED_DIAGNOSES  # noqa: E402
from tools.synthetic_cohort import GROUP_SIZES, build_cohort  # noqa: E402

TODAY = datetime.date(2027, 3, 14)   # fixed, so the site is reproducible

# A stripped base template: fragments, not whole pages.
FRAGMENT_BASE = """<div class="wrap {% block wrapclass %}{% endblock %}">
{% block content %}{% endblock %}
</div>
{% block scripts %}{% endblock %}"""


class Obj:
    def __init__(self, **kw): self.__dict__.update(kw)
    def __getattr__(self, n): return None
    def __getitem__(self, n): return self.__dict__.get(n)


def fmt_date(v, f="%d %b %Y"):
    return v.strftime(f) if hasattr(v, "strftime") else ""


def fmt_number(v, places=2):
    if v is None or v == "":
        return ""
    if isinstance(v, int) or float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.{places}f}"


env = Environment(loader=ChoiceLoader([
    DictLoader({"base.html": FRAGMENT_BASE}),
    FileSystemLoader(str(ROOT / "app" / "templates")),
]))
env.filters.update(fmt_date=fmt_date, fmt_number=fmt_number,
                   yes_no=lambda v: "" if v is None else ("Yes" if v else "No"))
env.globals.update(study_name="NASA GCR Outbred Mouse Study", study_short="NASA GCR",
                   protocol=P, today=lambda: TODAY)

VIEWER = Obj(username="", display_name="", role="technician", is_active=True,
             full_name="", email="", site="", initials="",
             must_change_password=False, can_edit=lambda: True,
             can_diagnose=lambda: True, is_admin=lambda: False)


def req(path="/"):
    return Obj(url=Obj(path=path, query=""), query_params={}, state=Obj(user=VIEWER))


# --------------------------------------------------------------- study shape
GROUP_META = {**__import__("app.sheet_reader", fromlist=["x"]).GROUP_META}
GROUPS, GBY = [], {}
for i, (code, meta) in enumerate(GROUP_META.items(), 1):
    label, rtype, dose, rate, fac, ctrl, order = meta
    g = Obj(id=i, code=code, label=label, radiation_type=rtype, dose_cgy=dose,
            dose_rate=rate, facility=fac, is_control=ctrl, sort_order=order,
            display=label, target_n=None, restraint_protocol="")
    GROUPS.append(g)
    GBY[code] = g

ANIMALS = []
for i, d in enumerate(build_cohort(), 1):
    a = Obj(id=i, mouse_id=d.mouse_id, sex=d.sex, group=GBY.get(d.group),
            group_id=GBY[d.group].id if d.group in GBY else None,
            dob=d.dob, family=d.family, generation=d.generation, coat=d.coat,
            ear_notch=d.ear, cage_card=d.cage_card, crate=d.crate,
            shipping_compartment=d.compartment, status=d.status,
            death_date=d.death_date, death_type=d.death_type,
            death_notes=d.comments, comments=d.comments,
            on_study=d.status == "alive", tattoo="",
            exclusion_reason=d.comments if d.status == "excluded" else "",
            biobank_satellite=False, echo_subset=False,
            cohort=Obj(name="NSRL / BNL (demonstration)"), source_row=d.source_row,
            label=str(d.mouse_id) if d.mouse_id is not None else f"[no ID #{i}]",
            necropsy=None, samples=[], histopath=[], echo_exams=[],
            observations=[], irradiations=[])
    a.current_age_days = (TODAY - d.dob).days
    a.age_at_death_days = (d.death_date - d.dob).days if d.death_date else None
    ANIMALS.append(a)

TOTAL = len(ANIMALS)
ALIVE = sum(1 for a in ANIMALS if a.status == "alive")
DIED = sum(1 for a in ANIMALS if a.status in ("dead", "euthanized"))
EXCLUDED = sum(1 for a in ANIMALS if a.status == "excluded")
OFF = [a for a in ANIMALS if a.status != "alive"]
BY_SEX = {}
for a in ANIMALS:
    if a.status == "alive":
        BY_SEX[a.sex] = BY_SEX.get(a.sex, 0) + 1

SUBJECT = next(a for a in ANIMALS if a.status in ("dead", "euthanized") and a.mouse_id)
OTHER_SEX = next(a for a in ANIMALS if a.sex != SUBJECT.sex and a.mouse_id)

GROUP_LIST = []
for g in GROUPS:
    rows = [a for a in ANIMALS if a.group is g]
    GROUP_LIST.append(dict(
        code=g.code, label=g.label, facility=g.facility,
        male=sum(1 for a in rows if a.sex == "Male"),
        female=sum(1 for a in rows if a.sex == "Female"),
        total=len(rows), alive=sum(1 for a in rows if a.status == "alive"),
        died=sum(1 for a in rows if a.status in ("dead", "euthanized")),
        order=g.sort_order))

VOCAB = [Obj(id=i, term=t, organ=o, organ_system=s, category=c, malignancy=m,
             tumor_class=tc, is_active=True, synonyms="", notes="",
             display=f"{o} - {t}" if o else t)
         for i, (t, s, o, c, m, tc) in enumerate(SEED_DIAGNOSES, 1)]

REPORT_ROWS = []
for g in GROUPS:
    for sex in ("Female", "Male"):
        rows = [a for a in ANIMALS if a.group is g and a.sex == sex]
        if not rows:
            continue
        ages = [a.age_at_death_days for a in rows if a.age_at_death_days is not None]
        REPORT_ROWS.append(dict(
            group=g, code=g.code, sex=sex, n=len(rows),
            alive=sum(1 for a in rows if a.status == "alive"),
            died=sum(1 for a in rows if a.status in ("dead", "euthanized")),
            necropsied=0, read=0, with_tumor=0, solid=0, leuk=0,
            median_age=sorted(ages)[len(ages) // 2] if ages else None,
            mean_age=None, solid_pct=None, leuk_pct=None, order=g.sort_order))


def necropsy_ctx(subject):
    groups = {}
    for i, (system, organ) in enumerate(P.organ_checklist_for(subject.sex), 1):
        groups.setdefault(system, []).append(
            Obj(id=f"{subject.sex[0]}{i}", organ=organ, organ_system=system,
                result="not examined", examined=False, note="", sort_order=i * 10))
    samples, n = [], 0
    for row in P.sample_template(subject.sex, satellite=True, cardiovascular=True):
        n += 1
        samples.append(Obj(id=f"{subject.sex[0]}{n}", animal_id=subject.id,
                           animal=subject, collected=False, collected_on=None,
                           collected_by="", not_collected_reason="",
                           cassette_number="", container_label="", freezer="",
                           box="", position="", shipped_on=None, shipped_to="",
                           located_on=None, location_display="",
                           has_location=False, **row))
    nec = Obj(id=1, animal_id=subject.id, status="in progress", necropsy_date=None,
              prosector="", euthanasia_method="", time_found_or_euthanized="",
              time_necropsy_start="", body_weight_g=None, body_condition_score=None,
              autolysis="none", external_exam_normal=True, external_findings="",
              tail_snip_taken=False, blood_smear_made=False,
              suspect_lymphoma_leukemia=False, lungs_infused=False,
              gi_infused=False, head_in_formical=False, head_decal_start=None,
              head_decal_end=None, brain_sectioned=False, carcass_disposition="",
              heart_weight_mg=None, lv_mass_mg=None, rv_mass_mg=None,
              heart_sections_collected=False, cassette_count=0, gross_summary="",
              notes="", trimmed_on=None, submitted_on=None, samples=samples,
              gross_findings=[], photos=[])
    return dict(
        animal=subject, necropsy=nec, organ_groups=groups,
        sample_groups={k: [s for s in samples if s.protocol_set == k]
                       for k in ["all mice", "satellite (Attachment B)", "cardiovascular"]},
        organs=[o for _, o in P.organ_checklist_for(subject.sex)], findings=[],
        photos=[], body_condition_scores=P.BODY_CONDITION_SCORES,
        autolysis_grades=P.AUTOLYSIS_GRADES, euthanasia_methods=P.EUTHANASIA_METHODS,
        finding_terms=P.GROSS_FINDING_TERMS, laterality=P.LATERALITY,
        statuses=P.NECROPSY_STATUSES, sample_types=P.SAMPLE_TYPES,
        preservation_methods=P.PRESERVATION_METHODS,
        destinations=P.SAMPLE_DESTINATIONS,
        conditional_samples=P.CONDITIONAL_SAMPLES,
        cassette_note=P.CASSETTE_BUDGET_NOTE)


PAGES = {
    "01-dashboard": ("dashboard.html", "Dashboard",
        f"The study at a glance: {TOTAL:,} mice, enrollment by group, the necropsy "
        f"pipeline, and the countdown to the 800-day endpoint.", dict(
        total=TOTAL, alive=ALIVE, on_study=ALIVE, excluded=EXCLUDED, died=DIED,
        by_sex=BY_SEX, necropsy_counts={}, total_necropsies=0,
        awaiting_necropsy=DIED, approaching=0, at_endpoint=0, horizon_days=60,
        endpoint_age=800, samples_collected=0, samples_unlocated=0,
        diagnoses_recorded=0, animals_with_diagnosis=0, awaiting_histopath=0,
        group_list=GROUP_LIST, recent_necropsies=[], due_animals=[])),
    "02-animals": ("animals/list.html", "Animals",
        f"The registry. Search by mouse ID, tail tattoo, cage card or family, then "
        f"click any mouse to follow it through the other screens.", dict(
        animals=[], groups=GROUPS, cohorts=[Obj(id=1, name="NSRL / BNL (demonstration)")],
        pager={"page": 1, "pages": 2, "per_page": 50, "total": TOTAL, "offset": 0,
               "has_prev": False, "has_next": True},
        params={}, sort_key="id", direction="asc", endpoint_age=800)),
    "03-animal": ("animals/detail.html", "Animal record",
        "Everything known about one mouse: clinical history, samples, diagnoses "
        "and echocardiography.", dict(
        animal=SUBJECT, observations=[], irradiations=[], samples=[], findings=[],
        echo_exams=[], endpoint_age=800, death_types=P.DEATH_TYPES)),
    "04-necropsy": ("necropsy/form.html", "Necropsy",
        "The bench form, following the 2016 GRSD standard operating procedure. "
        "The organ checklist and sample list are generated from the protocol; both "
        "are shown unfilled. The organ tick boxes work.", necropsy_ctx(SUBJECT)),
    "05-histopath": ("histopath/case.html", "Histopath",
        "Blocks and slides, microscopic diagnoses, the round cell IHC panel, and "
        "the lung micrometastasis check required for every solid-tumour mouse.", dict(
        animal=SUBJECT, blocks=[], findings=[], ihc={}, lung_check=None,
        diagnoses=VOCAB, all_organs=P.histopath_organs_for(SUBJECT.sex),
        severity_grades=P.SEVERITY_GRADES, distribution_terms=P.DISTRIBUTION_TERMS,
        malignancy_terms=P.MALIGNANCY_TERMS, tumor_classes=P.TUMOR_CLASSES,
        laterality=P.LATERALITY, slide_stains=P.SLIDE_STAINS,
        ihc_markers=P.IHC_MARKERS, ihc_results=P.IHC_RESULTS,
        has_solid_tumor=False, has_round_cell=False)),
    "06-vocabulary": ("histopath/diagnoses.html", "Vocabulary",
        f"All {len(SEED_DIAGNOSES)} seeded terms, from INHAND and the Society of "
        f"Toxicologic Pathology nomenclature. Editable, and free text is always "
        f"accepted on a case.", dict(
        diagnoses=VOCAB, params={}, usage={}, organ_systems=P.ORGAN_SYSTEMS,
        all_organs=P.ALL_ORGANS, malignancy_terms=P.MALIGNANCY_TERMS,
        tumor_classes=P.TUMOR_CLASSES)),
    "07-samples": ("samples/locate.html", "Samples",
        "Batch assignment of freezer, box and position, done after the bench work "
        "rather than during it.", dict(
        samples=[], params={}, sample_types=P.SAMPLE_TYPES,
        preservation_methods=P.PRESERVATION_METHODS, existing_boxes=[],
        existing_freezers=[])),
    "08-reports": ("reports/home.html", "Reports",
        "The contract deliverables. Enrollment is real for this synthetic cohort; "
        "every pathology column reads zero because no necropsies are recorded.", dict(
        rows=REPORT_ROWS,
        totals={"animals": TOTAL - EXCLUDED, "alive": ALIVE, "died": DIED, "diagnosed": 0},
        qc=dict(dead_without_necropsy=DIED, necropsy_in_progress=0,
                necropsy_without_diagnosis=0, missing_dob=0,
                missing_death_date=sum(1 for a in OFF if not a.death_date),
                no_mouse_id=sum(1 for a in ANIMALS if a.mouse_id is None),
                samples_unlocated=0, required_not_collected=0,
                lung_check_outstanding=0),
        survival_note="Time is age in days. For tumour-free curves the event is the "
                      "presence of that tumour class at necropsy and the observation "
                      "time is age at death, because tumours are detected only at "
                      "necropsy. Animals still alive are censored at their current age.",
        endpoint_age=800, gonad_note=P.GONAD_ASSUMPTION_NOTE)),
    "09-quality": ("reports/qc.html", "Data quality",
        "What stands between the study and a clean annual report, each entry "
        "linking to the record.", dict(
        dead_no_necropsy=[a for a in ANIMALS if a.status in ("dead", "euthanized")],
        in_progress=[], missing_dates=[a for a in OFF if not a.death_date],
        required_missing=[], lung_outstanding=[],
        no_id=[a for a in ANIMALS if a.mouse_id is None])),
    "10-echo": ("echo/animal.html", "Echo",
        "The optional cardiovascular deliverable: five protocol timepoints, 41 "
        "direct measurements per exam, 15 indices calculated on save.", dict(
        animal=OTHER_SEX, exams=[], timepoints=P.ECHO_TIMEPOINTS,
        field_groups=DIRECT_FIELD_GROUPS, calculated_fields=CALCULATED_FIELDS)),
}


# --------------------------------------------------------------------------
# Assemble the walkthrough
# --------------------------------------------------------------------------

CSS = (ROOT / "app" / "static" / "css" / "app.css").read_text(encoding="utf-8")

FIELDS = ["id", "sex", "grp", "dob", "fam", "gen", "coat", "ear", "cage",
          "crate", "comp", "st", "dd", "dt", "cmt", "src"]
ROWS = [[a.mouse_id, "F" if a.sex == "Female" else "M",
         a.group.code if a.group else "", a.dob.isoformat() if a.dob else None,
         a.family, a.generation, a.coat, a.ear_notch, a.cage_card, a.crate,
         a.shipping_compartment, a.status,
         a.death_date.isoformat() if a.death_date else None, a.death_type,
         a.comments, a.source_row] for a in ANIMALS]
GROUP_JSON = {g.code: {"label": g.label, "type": g.radiation_type,
                       "dose": g.dose_cgy, "rate": g.dose_rate,
                       "facility": g.facility} for g in GROUPS}

SHELL_CSS = """
.shell-head{background:var(--ink);color:#fff;padding:16px 20px 0;position:sticky;top:0;z-index:60}
.shell-head .inner{max-width:1500px;margin:0 auto}
.shell-title{font-size:16px;font-weight:650;letter-spacing:-.01em}
.shell-title a{color:#fff}
.shell-sub{font-size:12.5px;color:#9aa6b2;margin-top:2px}
.shell-tabs{display:flex;gap:2px;flex-wrap:wrap;margin-top:13px}
.shell-tabs button{background:none;border:none;border-bottom:2px solid transparent;
 color:#c7d0d9;font:inherit;font-size:13.5px;padding:8px 12px;cursor:pointer;
 border-radius:5px 5px 0 0}
.shell-tabs button:hover{background:rgba(255,255,255,.08);color:#fff}
.shell-tabs button[aria-selected="true"]{color:#fff;border-bottom-color:#4db6c4;font-weight:580}
.shell-note{background:var(--warn-soft);border-bottom:1px solid #ecd9b4;color:#7a4800;
 padding:8px 20px;font-size:12.5px;text-align:center}
.page-section{display:none}.page-section.active{display:block}
.page-caption{max-width:1500px;margin:0 auto;padding:18px 20px 0}
.page-caption p{margin:0;color:var(--ink-3);font-size:13.5px}
.anchor-nav{top:0!important}
tbody tr[data-pick]{cursor:pointer}
tbody tr[data-pick]:hover{background:var(--accent-soft)}
.sel-bar{background:var(--accent-soft);border-bottom:1px solid #bcd6d9;padding:7px 20px;
 font-size:13px;color:var(--accent-dark);display:none}
.sel-bar.on{display:block}
.sel-bar .inner{max-width:1500px;margin:0 auto;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.sel-bar button{background:#fff;border:1px solid #bcd6d9;color:var(--accent-dark);font:inherit;
 font-size:12.5px;padding:3px 10px;border-radius:5px;cursor:pointer}
.sel-bar button:hover{background:var(--accent);color:#fff;border-color:var(--accent)}
@media print{.shell-head,.shell-note,.sel-bar{display:none!important}
 .page-section{display:block!important;page-break-after:always}}
"""

off_rows = "".join(
    f"<tr><td class='mono'>{a.label}</td><td>{a.sex}</td>"
    f"<td>{a.group.code if a.group else ''}</td><td>{a.status}</td>"
    f"<td class='nowrap'>{fmt_date(a.death_date) or '<span class=muted>not recorded</span>'}</td>"
    f"<td class='small muted'>{a.comments}</td></tr>" for a in OFF)

ABOUT = f"""
<div class="wrap wrap-narrow">
  <div class="page-head"><div>
    <h1>Mouse Necropsy and Pathology</h1>
    <div class="sub">Interface walkthrough, with a synthetic cohort</div>
  </div></div>
  <div class="panel"><div class="panel-body">
    <div class="msg warn">
      <strong>Every animal here is invented.</strong> The group structure and sample
      sizes come from the published study design; the mice, dates, cage cards and
      families are generated. No record from the live study appears on this site.
    </div>
    <p>This is the real interface, rendered from the application's own templates.
    Buttons do not save anything, but the <strong>Animals</strong> tab genuinely
    works: search {TOTAL:,} mice, then click one to follow it through its record,
    its necropsy form, its pathology case and its echo schedule.</p>
    <p class="small muted mb0">Try a mouse ID, a tail tattoo such as
    <span class="mono">F24</span>, or a cage card. The organ tick boxes on the
    Necropsy tab work too.</p>
  </div></div>

  <div class="panel">
    <div class="panel-head"><h2>What the application does</h2></div>
    <div class="panel-body"><div class="dl">
      <dt>Registry</dt><dd>Animals imported from the colony spreadsheet, with the
        radiation groups, doses and dose rates of the study design.</dd>
      <dt>Monitoring</dt><dd>Body weight, body condition, palpable masses, and the
        countdown to the 800-day endpoint.</dd>
      <dt>Necropsy</dt><dd>A standard operating procedure rendered as a form:
        organ checklist, gross findings with measurements, and a sample list
        generated per animal, including the satellite tissue set.</dd>
      <dt>Biospecimens</dt><dd>Collected at the bench, located in freezer boxes
        afterwards. Required samples cannot be deleted, only marked uncollected
        with a reason.</dd>
      <dt>Histopathology</dt><dd>Blocks, slides, and diagnoses from an editable
        INHAND-based vocabulary, with an immunohistochemistry panel and tissue
        microarray tracking.</dd>
      <dt>Echocardiography</dt><dd>Serial exams with 41 direct measurements and 15
        derived indices.</dd>
      <dt>Reporting</dt><dd>Kaplan-Meier-ready survival exports, tumour spectrum by
        group and sex, biobank manifests, and a tidy animal-level file for
        repository submission.</dd>
    </div></div>
  </div>

  <div class="panel">
    <div class="panel-head"><h2>Animals off study in this demonstration</h2></div>
    <div class="panel-body tight table-scroll">
      <table><thead><tr><th>Mouse</th><th>Sex</th><th>Group</th><th>Status</th>
        <th>Date of death</th><th>Comment</th></tr></thead>
        <tbody>{off_rows}</tbody></table>
    </div>
    <div class="panel-foot small muted">
      Including one animal whose tattoo could not be read. It is imported anyway,
      so it stays in the denominator of the survival analysis; dropping it would
      quietly change the result. The application never guesses a missing date,
      because a wrong date is a wrong survival time.
    </div>
  </div>
</div>
"""

items = [("about", "Overview", ABOUT, None)]
for pid, (tpl, title, caption, ctx) in PAGES.items():
    c = dict(ctx)
    c.update(request=req("/"), user=VIEWER, flash=None, error=None)
    body = env.get_template(tpl).render(**c)
    body = body.replace(' onchange="this.form.submit()"', "")
    items.append((pid, title, body, caption))

alt_ctx = necropsy_ctx(OTHER_SEX)
alt_ctx.update(request=req("/"), user=VIEWER, flash=None, error=None)
alt_necropsy = env.get_template("necropsy/form.html").render(**alt_ctx)

sections, tabs = [], []
for i, (pid, title, body, caption) in enumerate(items):
    cap = f'<div class="page-caption"><p>{caption}</p></div>' if caption else ""
    extra = (f'<div id="necropsy-alt" hidden data-sex="{OTHER_SEX.sex}">{alt_necropsy}</div>'
             if pid == "04-necropsy" else "")
    sections.append(f'<section class="page-section{" active" if i == 0 else ""}" '
                    f'id="sec-{pid}" role="tabpanel">{cap}'
                    f'<div class="page-body">{body}</div>{extra}</section>')
    tabs.append(f'<button role="tab" data-target="sec-{pid}" '
                f'aria-selected="{"true" if i == 0 else "false"}">{title}</button>')

SCRIPT = (ROOT / "tools" / "demo.js").read_text(encoding="utf-8")
SCRIPT = (SCRIPT.replace("__FIELDS__", json.dumps(FIELDS))
                .replace("__ROWS__", json.dumps(ROWS, separators=(",", ":")))
                .replace("__GROUPS__", json.dumps(GROUP_JSON, separators=(",", ":")))
                .replace("__DEFAULT__", str(SUBJECT.mouse_id)))

DOCS.mkdir(exist_ok=True)
walkthrough = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mouse Necropsy and Pathology &mdash; interface walkthrough</title>
<meta name="description" content="Interface walkthrough of an open-source application
for tracking mice through a lifetime radiation carcinogenesis study.">
<style>{CSS}{SHELL_CSS}</style>
</head>
<body>
<div class="shell-note">
  Demonstration with a synthetic cohort. No animal shown here is real. Nothing you
  change is saved.
</div>
<header class="shell-head"><div class="inner">
  <div class="shell-title"><a href="index.html">Mouse Necropsy and Pathology</a></div>
  <div class="shell-sub">Interface walkthrough</div>
  <div class="shell-tabs" role="tablist">{''.join(tabs)}</div>
</div></header>
<div class="sel-bar" id="sel-bar"><div class="inner">
  <span class="what"></span>
  <button data-go="03">Record</button>
  <button data-go="04">Necropsy</button>
  <button data-go="05">Histopath</button>
  <button data-go="10">Echo</button>
  <button data-go="02">Back to the list</button>
</div></div>
<main>{''.join(sections)}</main>
<script>{SCRIPT}</script>
</body>
</html>
"""
(DOCS / "walkthrough.html").write_text(walkthrough, encoding="utf-8")
print(f"docs/walkthrough.html   {len(walkthrough):,} bytes, {len(items)} tabs, "
      f"{len(ROWS):,} synthetic animals")


# --------------------------------------------------------------------------
# The landing page
# --------------------------------------------------------------------------

LANDING_CSS = """
body{background:#fff}
.hero{background:var(--ink);color:#fff;padding:54px 20px 46px}
.hero .inner{max-width:860px;margin:0 auto}
.hero h1{font-size:34px;letter-spacing:-.025em;margin:0 0 10px;font-weight:660;color:#fff}
.hero p{font-size:16.5px;line-height:1.55;color:#c7d0d9;margin:0 0 7px;max-width:640px}
.hero .tags{margin-top:22px;display:flex;gap:7px;flex-wrap:wrap}
.hero .tags span{border:1px solid rgba(255,255,255,.22);color:#9ddbe2;padding:3px 11px;
 border-radius:20px;font-size:12.5px}
.hero .cta{margin-top:28px;display:flex;gap:10px;flex-wrap:wrap}
.hero .cta a{display:inline-block;padding:10px 20px;border-radius:7px;font-weight:570;
 font-size:14.5px;text-decoration:none}
.hero .cta a.primary{background:#4db6c4;color:#06262c}
.hero .cta a.primary:hover{background:#6fcad6}
.hero .cta a.ghost{border:1px solid rgba(255,255,255,.3);color:#e3eaef}
.hero .cta a.ghost:hover{background:rgba(255,255,255,.1)}
.band{max-width:860px;margin:0 auto;padding:40px 20px}
.band h2{font-size:19px;letter-spacing:-.015em;margin:0 0 6px;font-weight:640}
.band .lede{color:var(--ink-3);margin:0 0 20px;font-size:14.5px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(248px,1fr));gap:16px}
.card{border:1px solid var(--line);border-radius:9px;padding:17px 18px;background:#fff}
.card h3{font-size:14.5px;margin:0 0 6px;font-weight:620;color:var(--ink)}
.card p{margin:0;font-size:13.5px;line-height:1.55;color:var(--ink-2)}
pre{background:#16191d;color:#e3eaef;padding:15px 17px;border-radius:8px;overflow-x:auto;
 font-size:13px;line-height:1.6}
pre code{font-family:var(--mono)}
.band.alt{background:#f6f7f9;max-width:none}
.band.alt>div{max-width:860px;margin:0 auto}
.foot{border-top:1px solid var(--line);padding:26px 20px 44px;text-align:center;
 color:var(--ink-3);font-size:13px}
.foot a{color:var(--accent)}
table.facts{width:100%;border-collapse:collapse;font-size:13.5px;margin-top:6px}
table.facts td{padding:7px 0;border-bottom:1px solid var(--line-2);vertical-align:top}
table.facts td:first-child{color:var(--ink-3);width:190px;padding-right:18px}
"""

n_organs_m = len(P.organ_checklist_for("Male"))
n_samples = len(P.sample_template("Female", satellite=True, cardiovascular=True))
n_direct = sum(len(f) for _, f in DIRECT_FIELD_GROUPS)

landing = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mouse Necropsy and Pathology</title>
<meta name="description" content="Open-source web application for tracking mice
through a lifetime radiation carcinogenesis study: registry, monitoring, structured
necropsy, biospecimen tracking, histopathology and survival analysis exports.">
<style>{CSS}{LANDING_CSS}</style>
</head>
<body>

<div class="hero"><div class="inner">
  <h1>Mouse Necropsy and Pathology</h1>
  <p>A web application for tracking mice through a lifetime radiation carcinogenesis
  study &mdash; from the animal registry and daily monitoring, through necropsy and
  biospecimen collection, to histopathology, and out to the survival, tumour spectrum
  and biobanking files a contract requires.</p>
  <p>Built for a NASA Human Research Program study of galactic cosmic ray simulation
  in outbred HS/Npt mice, and general enough for any lifetime carcinogenesis study.</p>
  <div class="tags">
    <span>Python</span><span>FastAPI</span><span>SQLite or Postgres</span>
    <span>No build step</span><span>MIT licensed</span>
  </div>
  <div class="cta">
    <a class="primary" href="walkthrough.html">Explore the interface &rarr;</a>
    <a class="ghost" href="https://github.com/OWNER/REPO">Source on GitHub</a>
  </div>
</div></div>

<div class="band">
  <h2>What it does</h2>
  <p class="lede">Seven areas, one database, one audit trail.</p>
  <div class="cards">
    <div class="card"><h3>Animal registry</h3>
      <p>Import a colony spreadsheet and keep the radiation groups, doses and dose
      rates of the study design. Search by mouse ID, tail tattoo or cage card.</p></div>
    <div class="card"><h3>Clinical monitoring</h3>
      <p>Weight, body condition, palpable masses, and a countdown to the study
      endpoint so nothing ages past it unnoticed.</p></div>
    <div class="card"><h3>Structured necropsy</h3>
      <p>A standard operating procedure rendered as a form: a {n_organs_m}-organ
      checklist where you tick only what is abnormal, gross findings with
      measurements, and a printable bench worksheet.</p></div>
    <div class="card"><h3>Biospecimen tracking</h3>
      <p>Up to {n_samples} samples generated per animal from the protocol, ticked off
      at the bench and given freezer positions afterwards in a batch.</p></div>
    <div class="card"><h3>Histopathology</h3>
      <p>Blocks, slides, and diagnoses from an editable vocabulary of
      {len(SEED_DIAGNOSES)} INHAND and STP terms, with an immunohistochemistry panel
      and tissue microarray tracking.</p></div>
    <div class="card"><h3>Echocardiography</h3>
      <p>Serial exams at protocol timepoints, {n_direct} direct measurements each,
      with fractional shortening, ejection fraction, cardiac output, E/A ratios and
      the Tei index derived on save.</p></div>
    <div class="card"><h3>Analysis exports</h3>
      <p>Kaplan-Meier-ready survival files for overall, solid-tumour-free and
      leukemia/lymphoma-free survival; tumour spectrum by group and sex; biobank
      manifests; a tidy animal-level file for repository submission.</p></div>
    <div class="card"><h3>Data quality</h3>
      <p>A standing list of what is outstanding: deaths with no necropsy, animals
      missing a date of death, required samples not collected, tumour-bearing mice
      whose lungs have not been examined.</p></div>
  </div>
</div>

<div class="band alt"><div>
  <h2>Design decisions worth knowing</h2>
  <p class="lede">The ones that shape the data rather than the interface.</p>
  <table class="facts">
    <tr><td>Tumour-free survival</td>
      <td>A tumour is observed only at necropsy, so there is no onset time. Time is
      age at death; the event is presence of that tumour class at necropsy. Animals
      alive are censored at their current age, and a column flags rows where no time
      could be computed rather than letting them distort a curve.</td></tr>
    <tr><td>Metastases</td>
      <td>Excluded from incidence counts, so one tumour that spread is not counted
      several times.</td></tr>
    <tr><td>Missing dates</td>
      <td>Never guessed. A comment reading <span class="mono">8/28</span> with no
      year is reported for a person to resolve, because a wrong year is a wrong
      survival time.</td></tr>
    <tr><td>Unidentified animals</td>
      <td>An animal whose identifier was lost is still imported, so it stays in the
      denominator. Dropping it would quietly change the result.</td></tr>
    <tr><td>Required samples</td>
      <td>Cannot be deleted, only marked uncollected with a reason. Those reasons are
      collected for review.</td></tr>
    <tr><td>Right ventricular EF</td>
      <td>Calculated because contracts ask for it, but labelled a geometry-dependent
      estimate everywhere it appears: the Teichholz formula assumes an ellipsoid
      ventricle that the right ventricle is not.</td></tr>
    <tr><td>Audit trail</td>
      <td>Every change recorded against a named account. Shared logins defeat it, so
      the documentation argues against them.</td></tr>
  </table>
</div></div>

<div class="band">
  <h2>Running it</h2>
  <p class="lede">Python 3.10 or newer. No database server, no Node, no build step.</p>
<pre><code>git clone https://github.com/OWNER/REPO.git
cd REPO
py -m pip install -r requirements.txt
py selftest.py     # 115 checks on a throwaway database
py run.py</code></pre>
  <p class="lede" style="margin-top:16px">Then open
  <span class="mono">http://127.0.0.1:8000</span>. The first run prints an
  administrator password once.</p>
  <p class="lede"><strong>selftest.py</strong> exercises the whole stack &mdash;
  sign-in, import, a complete necropsy through to diagnosis, every page, every
  export, permissions and the audit trail &mdash; on a temporary database it then
  deletes. Run it before trusting a deployment.</p>
  <p class="lede">For several people across sites, see
  <a href="https://github.com/OWNER/REPO/blob/main/DEPLOYMENT.md">DEPLOYMENT.md</a>:
  a 1-core, 2&nbsp;GB virtual machine is ample, SQLite handles the load, and one
  environment variable moves it to Postgres if your institution requires that.</p>
</div>

<div class="band alt"><div>
  <h2>Adapting it to another study</h2>
  <p class="lede">The protocol is data, not logic.</p>
  <p style="font-size:13.5px;line-height:1.6;color:var(--ink-2)">
  <span class="mono">app/protocol.py</span> holds the organ checklist, the sample
  templates, the preservation methods and the controlled terms.
  <span class="mono">app/vocabulary.py</span> holds the diagnosis list. Changing a
  collection protocol means editing those lists, not the application. The importer
  expects a spreadsheet with one sheet per sex; column names are mapped in
  <span class="mono">app/sheet_reader.py</span> and tolerate the whitespace and
  case variations real colony spreadsheets carry.</p>
</div></div>

<div class="foot">
  MIT licensed &middot;
  <a href="https://github.com/OWNER/REPO">GitHub</a> &middot;
  <a href="walkthrough.html">Interface walkthrough</a><br>
  <span style="font-size:12px">The walkthrough uses a synthetic cohort. No study
  data appears on this site.</span>
</div>

</body>
</html>
"""
(DOCS / "index.html").write_text(landing, encoding="utf-8")
(DOCS / ".nojekyll").write_text("", encoding="utf-8")
print(f"docs/index.html         {len(landing):,} bytes")
print(f"docs/.nojekyll          written (serves files beginning with an underscore)")
print("\nSet Pages to serve from the docs/ folder on the default branch.")
