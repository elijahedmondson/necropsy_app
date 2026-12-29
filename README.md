# Mouse Necropsy and Pathology

[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

A web application for tracking mice through a lifetime radiation carcinogenesis
study: from the animal registry and daily monitoring, through necropsy and
biospecimen collection, to histopathology, and out to the survival, tumour
spectrum and biobanking files a contract requires.

Built for a NASA Human Research Program study of galactic cosmic ray simulation
in outbred HS/Npt mice, and general enough for any lifetime carcinogenesis
study — the collection protocol and diagnosis vocabulary are data files, not
code.

**[Explore the interface →](https://edmondsonef.github.io/mouse-necropsy-pathology/walkthrough.html)**
 (a synthetic cohort; no study data)

---

## What it covers

| | |
|---|---|
| **Registry** | Animals imported from a colony spreadsheet, with radiation groups, doses and dose rates. Search by mouse ID, tail tattoo or cage card. |
| **Monitoring** | Weight, body condition, palpable masses, and a countdown to the study endpoint. |
| **Necropsy** | A standard operating procedure as a form: an organ checklist where you tick only what is abnormal, gross findings with measurements, and a printable bench worksheet. |
| **Biospecimens** | Samples generated per animal from the protocol, ticked off at the bench, given freezer positions afterwards in a batch. |
| **Histopathology** | Blocks, slides, and diagnoses from an editable vocabulary of 168 INHAND and STP terms, with an IHC panel and tissue microarray tracking. |
| **Echocardiography** | Serial exams, 41 direct measurements each, 15 indices derived on save. |
| **Reporting** | Kaplan-Meier-ready survival exports, tumour spectrum by group and sex, biobank manifests, a tidy animal-level file for repository submission. |
| **Data quality** | A standing list of what is outstanding, each entry linking to the record. |

Every change is recorded against a named account.

---

## Getting started

You need Python 3.10 or newer.

```
cd necropsy_app
py -m pip install -r requirements.txt
py selftest.py              # confirms everything works, on a throwaway database
py run.py
```

On Windows, `py` is the Python launcher. If your install does not have it, use
`python` instead. The `-m pip` form works even when `pip` is not on the PATH.

Then open <http://127.0.0.1:8000>.

The first time it runs, an administrator account is created and its password is
printed once to the console window. Sign in with it and you will be asked to set
a password of your own straight away.

Verified end to end on Windows with Python 3.15.3, fastapi 0.170.3,
starlette 1.11.2, SQLAlchemy 2.1.10 and Jinja2 3.1.6: 115 checks, all passing.

If `pip install` is blocked on your machine, the seven packages in
`requirements.txt` are all widely used and available from the standard index;
ask whoever manages the machine to allow them. Nothing else is needed: no
database server, no Node, no build step.

---

## Loading the animals

Go to **Admin → Import**, choose `BNL MICE FINAL.xlsx`, and leave **Dry run**
ticked the first time. The dry run reads the whole workbook and reports exactly
what it would do without writing anything. When the numbers look right, untick
it and run it again.

What the importer found in the file as supplied:

| | Rows | With a Mouse ID | Off study |
|---|---|---|---|
| MALES | 1,070 | 1,070 | 5 |
| FEMALES | 1,081 | 1,080 | 2 |
| **Total** | **2,151** | **2,150** | **7** |

A few things worth knowing about that import:

- **One female has no Mouse ID** (row 55 of FEMALES, cage card 70464, γ-75,
  comment "FD 8/29/26"). She is imported anyway, as an unidentified animal, so
  she stays in the denominator of the survival analysis. Dropping her would
  quietly change the result. She appears under **Reports → Data quality**, and
  you can give her an ID later if one is recovered.
- **Seven animals are marked 0 in the STATUS column.** The importer reads the
  Comments column to work out what happened: found dead, euthanised, or a cage
  accident. Two are marked "EXCLUDE STUDY" and come in with the status
  *excluded*, which keeps them out of the survival exports by default.
- **Two dates could not be read.** `8/28-euthz hydrocephalus` gives a month and
  day but no year, and `EXCLUDE FROM STUDY FD return from BNL` gives no date at
  all. The importer does **not** guess a year, because a wrong year is a wrong
  survival time. Both are listed in the import warnings and on the data quality
  page so you can set them by hand.
- **Spelling variants are tidied** (`2 R` → `2R`, `w` → `W`, generation 115 as a
  number → `"115"`), and every one of those changes is listed in the import
  report. Nothing is corrected silently.
- **Re-running the import updates rather than duplicates**, matched on mouse ID
  and sex. Anything typed into the application is kept; the spreadsheet only
  overwrites a field it actually has a value for.

The SUMMARY tab of the workbook totals 2,144, which is the count of *living*
animals (the sum of the STATUS column), not the number of rows. Both numbers are
correct, they just count different things. Note also that the males sheet holds
1,070 rows rather than the 1,071 mentioned when this was commissioned — worth a
look at the source file if that matters.

The CSU low dose rate groups are not in this workbook. The application already
has their group definitions (`LDR-γ-150`, `LDR-n-45`, `CSU-CTRL-SH`,
`CSU-CTRL-VIV`, `GCR-45-FX`), so those animals can be imported into a second
cohort when they exist.

---

## How the work flows

**Monitoring → Record observation.** Body weight, body condition 1–5, palpable
masses, and an action. Flagging "euthanize" surfaces the animal on the
monitoring page; it does not record a death.

**Monitoring → Record death.** Sets the date and manner of death, takes the
animal off study, and opens its necropsy — which builds the organ checklist for
that sex and the full protocol sample list in one step.

**Necropsy.** The bench form follows the 2016 GRSD SOP in order: session
details, external examination, the SOP steps (tail snip, blood smear, lung and
GI infusion, head into Formical-4), the organ-by-organ checklist, gross
findings with measurements, and the sample checklist. Recording a gross finding
marks that organ abnormal automatically, so the checklist and the findings
cannot disagree. Heads placed in Formical-4 appear on the worklist again after
48 hours.

**Samples.** Each necropsy generates its required samples from the protocol:
the tail snip, the three BTSC blocks from Attachment B, the SOP's fixed
tissues, and — for satellite animals — the snap-frozen set and both hindlimbs.
Lesion-driven samples (large spleen or thymic tumour, liver tumour, other
masses) are added with one click when you find one. You tick them off at the
bench, then assign freezer, box and position later in a batch from
**Samples → Assign locations**, which fills a box in reading order and skips
positions already taken.

A required sample can never be deleted, only marked not collected with a
reason. Those reasons are collected on the data quality page.

**Histopathology.** Blocks and slides, then diagnoses from an editable
vocabulary of 168 INHAND/STP-based terms, with free text always available so a
pathologist is never blocked by a missing term. The round cell IHC panel
(CD45, CD3, B220, Iba1, MPO) and tissue microarray cores live here too, as does
the lung micrometastasis check that the scope requires for every solid-tumour
mouse.

**Echocardiography.** Serial exams at baseline, 100, 200 and 400 days after
irradiation, and at 800 days of age. You enter the 41 direct measurements; the
15 calculated indices are derived on save.

---

## Reports and exports

Everything under **Reports** is a CSV you can open in R, Python, Excel or
Prism.

| File | What it is |
|---|---|
| `survival.csv` | One row per animal with `time_days` and event columns for overall, solid-tumour-free and leukemia/lymphoma-free survival |
| `tumor_spectrum.csv` | Incidence of each diagnosis by group and sex, with denominators |
| `btsc_manifest.csv` | Collected BTSC samples with animal metadata and storage location |
| `osdr_animal_level.csv` | One tidy row per animal for the Open Science Data Repository |
| plus | gross findings, histopathology, echocardiography, observations, samples, audit log |

### How survival is computed

A tumour in a lifetime study is only ever observed at necropsy, so there is no
true time of onset. The convention here, the same one used in the earlier GRSD
study, is:

- **Time** is the animal's age in days — at death for animals that died, at the
  date of export for animals still alive.
- **Overall survival event** is 1 for animals that died or were euthanised, 0
  otherwise. Animals that are *excluded* or *missing* are censored, never
  counted as deaths.
- **Tumour-free survival event** is 1 if that class of tumour was found at
  necropsy. Animals that died without it, and animals still alive, are
  censored.
- A `usable_for_survival` column flags rows where no time could be computed
  (missing date of birth or death), so you can filter them rather than have
  them silently distort a curve.

Metastases are excluded from incidence counts in the tumour spectrum, so a
single tumour that spread is not counted several times.

A ready-made Kaplan-Meier in R:

```r
library(survival)
d <- read.csv("survival.csv")
d <- subset(d, usable_for_survival == 1)
fit <- survfit(Surv(time_days, overall_event) ~ group + sex, data = d)
plot(fit)

# solid tumour-free survival
survfit(Surv(time_days, solid_tumor_free_event) ~ group, data = d)
```

### Data quality

**Reports → Data quality** lists the records standing between you and a clean
annual report: deaths with no necropsy, necropsies still open, animals off
study with no date of death, solid-tumour mice whose lungs have not been
examined, and required samples recorded as not collected. Each entry links
straight to the record.

---

## Running it for people at two sites

For 3–5 people split between Colorado State and Frederick, a server on one
person's laptop will not do: both sites need to reach the same database.

The application is built to move without any code change. Three options, in
rough order of effort:

1. **A virtual machine at one institution.** Run it on a CSU or NIH-managed
   host, reachable over the institutional network or VPN. Keep SQLite; it
   handles this load comfortably. Put it behind nginx or IIS with HTTPS, and
   set `NECROPSY_SECRET_KEY` so sessions survive a restart.

2. **The same, with Postgres.** If your IT group would rather you used a managed
   database, set one environment variable and nothing else changes:
   ```
   NECROPSY_DATABASE_URL=postgresql+psycopg://user:password@host:5432/necropsy
   ```

3. **A small cloud host.** Works, but check first whether NASA or NIH policy
   permits study data off institutional infrastructure.

Settings:

| Variable | Default | Notes |
|---|---|---|
| `NECROPSY_DATABASE_URL` | local SQLite file | Postgres connection string to move off SQLite |
| `NECROPSY_SECRET_KEY` | generated and stored | **Set this on a shared server** |
| `NECROPSY_DATA_DIR` | `./data` | Database, photographs and uploaded workbooks |
| `NECROPSY_HOST` | `127.0.0.1` | Use `0.0.0.0` to accept connections from other machines |
| `NECROPSY_PORT` | `8000` | |
| `NECROPSY_SESSION_HOURS` | `12` | How long a sign-in lasts |
| `NECROPSY_ENDPOINT_AGE_DAYS` | `800` | Study endpoint |
| `NECROPSY_SATELLITE_N` | `10` | Attachment B satellite animals per group |
| `NECROPSY_ECHO_N` | `30` | Echo subset per sex per group |

Serve it over HTTPS if it is reachable beyond one machine. Session cookies are
marked `secure` automatically when the request arrives over HTTPS.

### Accounts

Four roles: **viewer** (read only), **technician** (animals, necropsies,
samples), **pathologist** (adds diagnoses and the vocabulary), **administrator**
(adds users and imports). Create accounts under **Admin → Users**; each person
sets their own password at first sign in.

### Backups

Everything lives in `data/`: the database, the photographs and the imported
workbooks. Back up that whole folder.

With SQLite, copy the database safely while the application is running:

```
sqlite3 data/necropsy.db ".backup data/backup-2027-01-15.db"
```

Copying the `.db` file with the server running risks a torn copy, because the
database runs in WAL mode. A nightly scheduled task running that one command is
enough. Every change is recorded in the audit log, exportable from
**Admin → Audit log**, which also serves the data management plan.

---

## One assumption to confirm

Attachment B names the **ovary** in both the frozen (left) and fixed (right)
satellite tissue lists, but names no male gonad. The application substitutes the
**testis** for males. That seemed clearly right, but it is an interpretation of
the contract rather than something it states, so please confirm it with the
Space Radiation Element before the first male satellite necropsy. The note
appears on the reports page and in the sample list so it does not get lost.

---

## What is inside

```
necropsy_app/
  run.py                 start the server
  selftest.py            end-to-end check on a throwaway database
  requirements.txt
  app/
    main.py              routes, error handling, startup
    models.py            the database schema
    protocol.py          SOP tissue lists, organ checklist, controlled terms
    vocabulary.py        168 seeded diagnosis terms
    echo_calc.py         echocardiography indices
    sheet_reader.py      spreadsheet parsing and cleaning
    importer.py          loading animals into the database
    auth.py              passwords, sessions, roles, audit trail
    routers/             one module per area of the application
    templates/           34 pages
    static/              stylesheet and the animal picker
  data/                  created on first run: database, photos, uploads
```

The protocol lives in `protocol.py` as plain data — tissue lists, the organ
checklist, the preservation methods — so the collection protocol can be adjusted
without touching application logic.

### A note on RV ejection fraction

The scope of work asks for RV-EF, so it is calculated and exported. It uses the
Teichholz cube formula, which assumes an ellipsoid ventricle that the right
ventricle is not, so it is labelled a geometry-dependent estimate everywhere it
appears. RV fractional shortening and the tricuspid E/A ratio are the more
defensible right-heart numbers from the same exam.

---

## If something goes wrong

Run `python selftest.py`. It exercises sign-in, the import, a full necropsy
through to diagnosis and export, permissions and the audit trail, and tells you
which specific check failed. It never touches your real data.

---

## Documentation

| | |
|---|---|
| [`GUIDE.md`](GUIDE.md) | For the people entering data: daily round, bench workflow, sample handling. |
| [`DEPLOYMENT.md`](DEPLOYMENT.md) | Running it for a team across sites: server specification, service configuration, HTTPS, backups, security checklist. |
| [`PROTOCOL-REVIEW.md`](PROTOCOL-REVIEW.md) | Every collection decision baked into the application, with the reasoning and the open questions. |

## Adapting it to another study

The protocol is data, not logic.

- `app/protocol.py` — organ checklist, sample templates, preservation methods, controlled terms
- `app/vocabulary.py` — the diagnosis list, with the tumour classification that drives the survival curves
- `app/sheet_reader.py` — spreadsheet column mapping, tolerant of the whitespace and case variations real colony spreadsheets carry

Changing a collection protocol means editing those lists.

## Testing

```
py selftest.py
```

Builds a throwaway database in a temporary folder, drives the application
through its ASGI interface — sign-in, import, a complete necropsy through to
diagnosis, every page, every export, permissions, the audit trail — then
deletes it. No test framework to install.

## Rebuilding the demonstration site

```
py tools/build_demo.py
```

Renders `docs/` from the application's own templates against a synthetic
cohort, so the published site cannot drift from the code. Re-run after changing
a template.

## Contributing

Issues and pull requests are welcome. If you are adapting this for another
study and something in the protocol layer is awkward to change, that is worth
raising — it is meant to be the part you edit.

## Licence

MIT. See [`LICENSE`](LICENSE).
