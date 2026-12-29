"""End-to-end self-test.

Run this once after installing the dependencies, and again whenever you change
something:

    python selftest.py

It works on a throwaway database in a temporary folder and never touches your
real data. It drives the application through its ASGI interface, so it
exercises the real routes, the real templates and the real queries, with no
extra test libraries to install.

If your copy of BNL MICE FINAL.xlsx sits beside this folder it is imported too,
and the counts are checked against the spreadsheet.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import traceback
from datetime import date, timedelta
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent

# Point the application at a scratch database before importing it.
_TMP = Path(tempfile.mkdtemp(prefix="necropsy_selftest_"))
os.environ["NECROPSY_DATA_DIR"] = str(_TMP)
os.environ["NECROPSY_SECRET_KEY"] = "selftest-key-not-for-real-use"
os.environ["NECROPSY_ADMIN_PASSWORD"] = "selftest-password-1234"
sys.path.insert(0, str(HERE))

PASSED = 0
FAILED: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    global PASSED
    if condition:
        PASSED += 1
        print(f"  ok    {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}{('  -> ' + detail) if detail else ''}")
    return condition


def section(title: str) -> None:
    print(f"\n{title}\n" + "-" * len(title))


# --------------------------------------------------------------------------
# A very small ASGI client, so no test dependency is needed
# --------------------------------------------------------------------------


class Client:
    def __init__(self, app):
        self.app = app
        self.cookies: dict[str, str] = {}
        self._lifespan_task = None
        self._receive_queue: asyncio.Queue | None = None

    async def startup(self) -> None:
        self._receive_queue = asyncio.Queue()
        self._send_queue = asyncio.Queue()

        async def receive():
            return await self._receive_queue.get()

        async def send(message):
            await self._send_queue.put(message)

        self._lifespan_task = asyncio.create_task(
            self.app({"type": "lifespan", "asgi": {"version": "3.0"}}, receive, send)
        )
        await self._receive_queue.put({"type": "lifespan.startup"})
        message = await asyncio.wait_for(self._send_queue.get(), timeout=60)
        if message["type"] == "lifespan.startup.failed":
            raise RuntimeError(f"Startup failed: {message.get('message')}")

    async def shutdown(self) -> None:
        if self._receive_queue is None:
            return
        await self._receive_queue.put({"type": "lifespan.shutdown"})
        try:
            await asyncio.wait_for(self._send_queue.get(), timeout=20)
        except asyncio.TimeoutError:
            pass
        if self._lifespan_task:
            self._lifespan_task.cancel()

    async def request(
        self,
        method: str,
        path: str,
        data: dict | None = None,
        files: dict | None = None,
        follow: bool = True,
        depth: int = 0,
    ):
        query = ""
        if "?" in path:
            path, _, query = path.partition("?")

        body = b""
        headers = [(b"host", b"testserver")]
        if self.cookies:
            jar = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            headers.append((b"cookie", jar.encode()))

        if files is not None:
            # multipart/form-data, so the file upload path is exercised the
            # same way a browser exercises it.
            boundary = "----selftestboundary7MA4YWxkTrZu0gW"
            parts: list[bytes] = []
            for key, value in (data or {}).items():
                parts.append(
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                    f"{value}\r\n".encode()
                )
            for key, (filename, content, ctype) in files.items():
                parts.append(
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{key}"; '
                    f'filename="{filename}"\r\n'
                    f"Content-Type: {ctype}\r\n\r\n".encode()
                )
                parts.append(content)
                parts.append(b"\r\n")
            parts.append(f"--{boundary}--\r\n".encode())
            body = b"".join(parts)
            headers.append(
                (b"content-type", f"multipart/form-data; boundary={boundary}".encode())
            )
            headers.append((b"content-length", str(len(body)).encode()))
        elif data is not None:
            body = urlencode(data, doseq=True).encode()
            headers.append((b"content-type", b"application/x-www-form-urlencoded"))
            headers.append((b"content-length", str(len(body)).encode()))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": query.encode(),
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }

        sent = {"status": None, "headers": [], "body": b""}
        request_done = False

        async def receive():
            nonlocal request_done
            if not request_done:
                request_done = True
                return {"type": "http.request", "body": body, "more_body": False}
            # Wait rather than reporting a disconnect. A real client does not
            # hang up the instant its request body has been read, and Starlette
            # races a disconnect listener against the response body, so an
            # immediate disconnect can cancel the body before it is sent. The
            # app cancels this when the response finishes.
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        async def send(message):
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
                sent["headers"] = message.get("headers", [])
            elif message["type"] == "http.response.body":
                sent["body"] += message.get("body", b"")

        await self.app(scope, receive, send)

        for key, value in sent["headers"]:
            if key.lower() == b"set-cookie":
                jar = SimpleCookie()
                jar.load(value.decode())
                for name, morsel in jar.items():
                    if morsel.value:
                        self.cookies[name] = morsel.value
                    else:
                        self.cookies.pop(name, None)

        location = None
        for key, value in sent["headers"]:
            if key.lower() == b"location":
                location = value.decode()

        if follow and sent["status"] in (301, 302, 303, 307, 308) and location and depth < 5:
            return await self.request("GET", location, follow=True, depth=depth + 1)

        return Response(sent["status"], sent["body"], sent["headers"], location)


class Response:
    def __init__(self, status, body, headers, location=None):
        self.status = status
        self.body = body
        self.headers = headers
        self.location = location

    @property
    def text(self) -> str:
        # CSV downloads carry a byte order mark so Excel reads them as UTF-8;
        # strip it so header comparisons are not thrown by an invisible
        # character on the first column name.
        return self.body.decode("utf-8", errors="replace").lstrip("\ufeff")

    def json(self):
        return json.loads(self.body)

    def __repr__(self) -> str:
        return f"<Response {self.status} {len(self.body)}b>"


# --------------------------------------------------------------------------
# The test run
# --------------------------------------------------------------------------


async def run() -> None:
    section("Importing the application")
    from app.main import app
    from app.database import SessionLocal
    from app import models, protocol

    client = Client(app)
    await client.startup()
    check("application starts up", True)

    # --- sign in -------------------------------------------------------
    section("Authentication")
    r = await client.request("GET", "/", follow=False)
    check("anonymous request is redirected to the login page",
          r.status in (302, 303, 307) and "/login" in (r.location or ""),
          f"status={r.status} location={r.location}")

    r = await client.request(
        "POST", "/login",
        {"username": "admin", "password": "wrong-password", "next": "/"},
        follow=False,
    )
    check("a wrong password is rejected", r.status == 401, f"status={r.status}")

    r = await client.request(
        "POST", "/login",
        {"username": "admin", "password": "selftest-password-1234", "next": "/"},
        follow=False,
    )
    check("the right password signs in", r.status == 303, f"status={r.status}")
    check("a session cookie is issued", "necropsy_session" in client.cookies)

    # The seeded account must change its password before anything else.
    r = await client.request(
        "POST", "/account/password",
        {"new_password": "selftest-password-5678",
         "confirm_password": "selftest-password-5678"},
        follow=False,
    )
    check("first-run password change is accepted", r.status == 303, f"status={r.status}")

    # --- import --------------------------------------------------------
    section("Importing animals")
    workbook = None
    for candidate in (
        HERE.parent / "BNL MICE FINAL.xlsx",
        HERE.parent / "BNL MICE FINALE.xlsx",
        HERE / "BNL MICE FINAL.xlsx",
    ):
        if candidate.exists():
            workbook = candidate
            break

    if workbook is None:
        print("  (spreadsheet not found beside the application; using synthetic animals)")
        from app.importer import ensure_groups
        with SessionLocal() as db:
            groups = ensure_groups(db)
            cohort = models.Cohort(name="Self test", facility="test")
            db.add(cohort)
            db.flush()
            for i in range(1, 25):
                db.add(models.Animal(
                    mouse_id=i, sex="Female" if i % 2 else "Male",
                    cohort_id=cohort.id,
                    group_id=groups["GCR-45"].id,
                    dob=date.today() - timedelta(days=700),
                ))
            db.commit()
        expected_total = 24
    else:
        from app.importer import import_workbook
        with SessionLocal() as db:
            dry = import_workbook(db, workbook, dry_run=True)
            check("dry run reads the workbook without writing",
                  dry.rows_read > 0 and dry.created > 0, f"{dry.rows_read} rows")
            after_dry = db.query(models.Animal).count()
            check("dry run left the database untouched", after_dry == 0,
                  f"{after_dry} animals present")

            report = import_workbook(db, workbook, dry_run=False)
            print(f"  read {report.rows_read} rows from {', '.join(report.sheets)}")
            print(f"  created {report.created}, updated {report.updated}, "
                  f"off study {report.off_study}, no ID {report.without_mouse_id}")
            for w in report.warnings[:6]:
                print(f"    warning: {w}")

        with SessionLocal() as db:
            total = db.query(models.Animal).count()
            males = db.query(models.Animal).filter_by(sex="Male").count()
            females = db.query(models.Animal).filter_by(sex="Female").count()
            no_id = db.query(models.Animal).filter(
                models.Animal.mouse_id.is_(None)).count()
            off = db.query(models.Animal).filter(
                models.Animal.on_study.is_(False)).count()
        expected_total = total
        print(f"  database now holds {total} animals: {males} male, {females} female")
        check("every spreadsheet row became an animal",
              total == report.created, f"{total} vs {report.created}")
        check("the row with no Mouse ID was kept", no_id >= 1, f"{no_id} found")
        check("animals marked 0 in the sheet are off study", off >= 1, f"{off} found")

        # Re-import must update rather than duplicate.
        with SessionLocal() as db:
            again = import_workbook(db, workbook, dry_run=False)
        with SessionLocal() as db:
            total_after = db.query(models.Animal).count()
        check("re-importing updates instead of duplicating",
              total_after == total and again.created == 0,
              f"{total_after} animals, {again.created} created")

        # The same import, but driven through the web form, because that is
        # how it is actually used and it takes a different code path: a
        # multipart upload, and sheet names typed by hand.
        section("Importing through the web form")
        r = await client.request(
            "POST", "/admin/import",
            data={"sheets": "MALES, FEMALES",   # note: no trailing space typed
                  "cohort_name": "NSRL / BNL 2026", "dry_run": "1"},
            files={"workbook": (workbook.name, workbook.read_bytes(),
                                "application/vnd.openxmlformats-officedocument."
                                "spreadsheetml.sheet")},
        )
        page = r.text
        check("the upload is accepted", r.status == 200 and "Dry run result" in page,
              f"status={r.status} " + page[:200].replace("\n", " "))
        check("the form import did not say no workbook was chosen",
              "Choose a workbook" not in page)
        check("both sheets were read despite the trailing space in MALES ",
              "MALES" in page and "FEMALES" in page and "not in this workbook" not in page)
        found = re.search(r'<div class="label">Rows read</div>\s*<div class="value">([\d,]+)',
                          page)
        rows_read = int(found.group(1).replace(",", "")) if found else 0
        check("the form import read every row", rows_read == report.rows_read,
              f"{rows_read} via the form, {report.rows_read} direct")

    # --- a complete necropsy workflow ----------------------------------
    section("Necropsy workflow")
    with SessionLocal() as db:
        animal = db.query(models.Animal).filter(
            models.Animal.mouse_id.is_not(None),
            models.Animal.sex == "Female",
        ).order_by(models.Animal.mouse_id).first()
        animal.biobank_satellite = True
        animal.echo_subset = True
        db.commit()
        animal_id = animal.id
        animal_label = animal.label

    print(f"  using mouse {animal_label}")

    r = await client.request(
        "POST", "/monitoring/observe",
        {"animal_id": animal_id, "observed_on": str(date.today()),
         "observer": "Self test", "body_weight_g": "28.4",
         "body_condition_score": "3", "findings": "Routine check",
         "action": "monitor"},
        follow=False)
    check("an observation is recorded", r.status == 303, f"status={r.status}")

    r = await client.request(
        "POST", "/monitoring/death",
        {"animal_id": animal_id, "death_date": str(date.today()),
         "death_type": "euthanized - moribund",
         "death_notes": "Hunched, reduced activity",
         "start_necropsy": "1", "necropsy_date": str(date.today()),
         "prosector": "Self test", "euthanasia_method": "CO2 inhalation"},
        follow=False)
    check("a death is recorded and opens a necropsy", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        animal = db.get(models.Animal, animal_id)
        necropsy = db.query(models.Necropsy).filter_by(animal_id=animal_id).one_or_none()
        check("the animal is now off study",
              animal.status == "euthanized" and not animal.on_study, animal.status)
        check("a necropsy record exists", necropsy is not None)
        necropsy_id = necropsy.id
        organ_count = db.query(models.OrganExam).filter_by(necropsy_id=necropsy_id).count()
        samples = db.query(models.Sample).filter_by(necropsy_id=necropsy_id).all()
        check("the organ checklist was generated",
              organ_count == len(protocol.organ_checklist_for(animal.sex)),
              f"{organ_count} organs, expected "
              f"{len(protocol.organ_checklist_for(animal.sex))}")
        check("protocol samples were generated", len(samples) > 25, f"{len(samples)} samples")
        sets = {s.protocol_set for s in samples}
        check("the Attachment B satellite set is present",
              "satellite (Attachment B)" in sets, str(sets))
        check("the cardiovascular set is present", "cardiovascular" in sets, str(sets))
        tissues = " ".join(s.tissue for s in samples)
        check("female gonad is the ovary, not the testis",
              "Ovary" in tissues and "Testis" not in tissues)
        check("a tail snip is on every checklist", "Tail snip" in tissues)
        check("the three BTSC blocks are on the checklist",
              all(f"Block {n}" in tissues for n in (1, 2, 3)))
        sample_ids = [s.id for s in samples]

    r = await client.request("GET", f"/necropsy/{animal_id}")
    check("the necropsy bench form renders", r.status == 200 and "Organ examination" in r.text,
          f"status={r.status}")

    r = await client.request(
        "POST", f"/necropsy/{necropsy_id}/findings/add",
        {"organ": "Spleen", "finding": "enlargement", "length_mm": "22",
         "width_mm": "9", "color": "dark red", "consistency": "firm",
         "suspect_neoplasm": "1", "description": "Markedly enlarged spleen"},
        follow=False)
    check("a gross finding is added", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        finding = db.query(models.GrossFinding).filter_by(necropsy_id=necropsy_id).first()
        check("the finding was saved with its measurements",
              finding is not None and finding.length_mm == 22.0)
        exam = db.query(models.OrganExam).filter_by(
            necropsy_id=necropsy_id, organ="Spleen").one_or_none()
        check("the organ checklist was marked abnormal automatically",
              exam is not None and exam.result == "abnormal",
              exam.result if exam else "no spleen row")
        spleen_exam_id = exam.id if exam else None

    r = await client.request(
        "POST", f"/necropsy/{necropsy_id}/samples/conditional",
        {"trigger": "Large spleen or thymic tumor"}, follow=False)
    check("lesion-driven samples can be added", r.status == 303, f"status={r.status}")

    payload = {f"sample_{sid}_collected": "1" for sid in sample_ids[:12]}
    payload["status"] = "complete"
    r = await client.request(
        "POST", f"/necropsy/{necropsy_id}/samples/save", payload, follow=False)
    check("the sample checklist saves", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        collected = db.query(models.Sample).filter_by(
            necropsy_id=necropsy_id, collected=True).count()
        check("samples were marked collected", collected == 12, f"{collected} collected")

    r = await client.request(
        "POST", f"/necropsy/{necropsy_id}/save",
        {"necropsy_date": str(date.today()), "prosector": "Self test",
         "body_weight_g": "26.1", "body_condition_score": "2",
         "autolysis": "none", "external_exam_normal": "1",
         "tail_snip_taken": "1", "head_in_formical": "1",
         "heart_weight_mg": "142.5", "lv_mass_mg": "98.0", "rv_mass_mg": "31.0",
         "gross_summary": "Splenomegaly", "status": "complete",
         # The bench form always posts the organ checkboxes; include the one
         # that matters so the test mirrors a real save.
         f"organ_{spleen_exam_id}_abnormal": "1",
         f"organ_{spleen_exam_id}_note": "markedly enlarged"},
        follow=False)
    check("the necropsy saves and closes", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        spleen = db.get(models.OrganExam, spleen_exam_id)
        check("a ticked organ stays abnormal after a full save",
              spleen is not None and spleen.result == "abnormal",
              spleen.result if spleen else "missing")
        normals = db.query(models.OrganExam).filter_by(
            necropsy_id=necropsy_id, result="normal").count()
        check("every unticked organ is recorded as examined and normal",
              normals == len(protocol.organ_checklist_for("Female")) - 1,
              f"{normals} normal")

    with SessionLocal() as db:
        necropsy = db.get(models.Necropsy, necropsy_id)
        check("necropsy status is complete", necropsy.status == "complete", necropsy.status)
        check("decalcification start was filled in automatically",
              necropsy.head_decal_start is not None)
        check("the cassette count was recalculated", necropsy.cassette_count > 0,
              str(necropsy.cassette_count))

    # --- blocks, slides and diagnosis ----------------------------------
    section("Histopathology")
    r = await client.request(
        "POST", f"/necropsy/{necropsy_id}/blocks/generate", follow=False)
    check("the BTSC standard blocks are created", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        blocks = db.query(models.Block).filter_by(animal_id=animal_id).all()
        check("three standard blocks exist", len(blocks) == 3, f"{len(blocks)} blocks")
        block_id = blocks[0].id
        diagnosis = db.query(models.Diagnosis).filter(
            models.Diagnosis.term == "Lymphoma, follicular").first()
        check("the seeded vocabulary is present", diagnosis is not None)
        diagnosis_id = diagnosis.id if diagnosis else None
        vocab_count = db.query(models.Diagnosis).count()
        print(f"  vocabulary holds {vocab_count} terms")

    r = await client.request(
        "POST", f"/histopath/blocks/{block_id}/slides/add",
        {"stain": "H&E", "cut_on": str(date.today())}, follow=False)
    check("a slide is added to a block", r.status == 303, f"status={r.status}")

    r = await client.request(
        "POST", f"/histopath/{animal_id}/findings/add",
        {"diagnosis_id": diagnosis_id, "organ": "Spleen", "block_id": block_id,
         "severity": "marked", "distribution": "diffuse",
         "is_primary_tumor": "1", "is_cause_of_death": "1",
         "comment": "Effaces normal architecture"},
        follow=False)
    check("a diagnosis is recorded", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        finding = db.query(models.HistopathFinding).filter_by(animal_id=animal_id).first()
        check("the diagnosis inherited its class from the vocabulary",
              finding is not None and finding.tumor_class == "leukemia/lymphoma",
              finding.tumor_class if finding else "none")

    r = await client.request(
        "POST", f"/histopath/{animal_id}/ihc",
        {"block_id": block_id, "read_on": str(date.today()),
         "ihc_CD45_result": "positive", "ihc_CD45_intensity": "strong",
         "ihc_CD45_percent": "95", "ihc_CD3_result": "negative",
         "ihc_B220_result": "positive", "ihc_Iba1_result": "negative",
         "ihc_MPO_result": "negative"},
        follow=False)
    check("the IHC panel saves", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        ihc = db.query(models.IHCResult).filter_by(animal_id=animal_id).all()
        check("five IHC markers were stored", len(ihc) == 5, f"{len(ihc)} markers")

    r = await client.request(
        "POST", f"/histopath/{animal_id}/lungcheck",
        {"examined": "1", "micrometastases_present": "no",
         "examined_on": str(date.today())}, follow=False)
    check("the lung examination is recorded", r.status == 303, f"status={r.status}")

    # --- echocardiography ----------------------------------------------
    section("Echocardiography")
    r = await client.request(
        "POST", "/echo/exam/save",
        {"animal_id": animal_id, "timepoint": "baseline (pre-irradiation)",
         "exam_date": str(date.today()), "operator": "Self test",
         "lvidd": "4.0", "lvids": "2.8", "heart_rate_bpm": "480",
         "aortic_root_mm": "1.4", "av_vti": "45",
         "mv_e": "800", "mv_a": "500", "ivrt_ms": "18", "ivct_ms": "12",
         "av_at_ms": "20", "av_et_ms": "55"},
        follow=False)
    check("an echo exam saves", r.status == 303, f"status={r.status}")

    with SessionLocal() as db:
        exam = db.query(models.EchoExam).filter_by(animal_id=animal_id).first()
        check("fractional shortening was calculated",
              exam is not None and abs(exam.lv_fs - 30.0) < 0.01,
              str(exam.lv_fs) if exam else "no exam")
        check("ejection fraction was calculated",
              exam is not None and 60 < exam.lv_ef < 70, str(exam.lv_ef) if exam else "")
        check("cardiac output was calculated",
              exam is not None and exam.cardiac_output_ml_min > 0)
        check("the Tei index was calculated",
              exam is not None and abs(exam.tei_index - 0.5455) < 0.001)

    r = await client.request(
        "POST", "/echo/exam/save",
        {"animal_id": animal_id, "timepoint": "baseline (pre-irradiation)",
         "exam_date": str(date.today())}, follow=False)
    check("a duplicate timepoint is refused rather than silently overwritten",
          r.status == 303 and "err=" in (r.location or ""), r.location or "")

    # --- sample locations ------------------------------------------------
    section("Sample locations")
    with SessionLocal() as db:
        frozen = db.query(models.Sample).filter(
            models.Sample.collected.is_(True),
            models.Sample.sample_type != "FFPE cassette").all()
        frozen_ids = [s.id for s in frozen]

    if frozen_ids:
        r = await client.request(
            "POST", "/samples/locate",
            {"sample_ids": frozen_ids, "freezer": "-80 #2", "box": "GCR-FR-001",
             "mode": "auto", "box_rows": "9", "box_columns": "9"},
            follow=False)
        check("a batch of samples is placed in a box", r.status == 303, f"status={r.status}")
        with SessionLocal() as db:
            placed = db.query(models.Sample).filter(
                models.Sample.box == "GCR-FR-001").all()
            positions = [s.position for s in placed]
            check("positions were assigned", len(placed) == len(frozen_ids),
                  f"{len(placed)} placed")
            check("positions are unique within the box",
                  len(set(positions)) == len(positions), str(positions))
            check("positions start at A1", "A1" in positions, str(positions[:4]))
    else:
        print("  (no frozen samples were collected, skipping)")

    # --- every page renders ---------------------------------------------
    section("Every page renders")
    pages = [
        "/", "/animals", f"/animals/{animal_id}", f"/animals/{animal_id}/edit",
        "/animals/new", "/monitoring", "/monitoring/observe", "/monitoring/death",
        "/necropsy", f"/necropsy/{animal_id}", f"/necropsy/{animal_id}/worksheet",
        "/necropsy/worksheet/blank?sex=Female", "/necropsy/worksheet/blank?sex=Male",
        "/samples", "/samples/locate",
        "/histopath", "/histopath?view=diagnosed", f"/histopath/{animal_id}",
        "/histopath/diagnoses", "/histopath/tma",
        "/echo", "/echo/exam", f"/echo/animal/{animal_id}",
        "/reports", "/reports/spectrum", "/reports/qc",
        "/admin", "/admin/users", "/admin/groups", "/admin/import",
        "/admin/subsets", "/admin/audit", "/account", "/account/password",
    ]
    for page in pages:
        r = await client.request("GET", page)
        ok = r.status == 200
        detail = ""
        if not ok:
            detail = f"status={r.status} " + r.text[:300].replace("\n", " ")
        check(f"GET {page}", ok, detail)

    # --- exports ---------------------------------------------------------
    section("Exports")
    exports = [
        "/animals/export.csv", "/monitoring/export.csv",
        "/necropsy/export/findings.csv", "/samples/export.csv",
        "/histopath/export/findings.csv", "/echo/export.csv",
        "/reports/survival.csv", "/reports/spectrum.csv",
        "/reports/btsc_manifest.csv", "/reports/osdr.csv", "/admin/audit.csv",
    ]
    for path in exports:
        r = await client.request("GET", path)
        lines = r.text.splitlines()
        ok = r.status == 200 and len(lines) >= 1 and "," in lines[0]
        check(f"GET {path} ({max(0, len(lines) - 1)} rows)", ok,
              f"status={r.status}")

    # --- the survival export is the key deliverable ----------------------
    section("Survival export contents")
    r = await client.request("GET", "/reports/survival.csv")
    lines = r.text.splitlines()
    header = lines[0].split(",") if lines else []
    for column in ("time_days", "overall_event", "solid_tumor_free_event",
                   "leukemia_lymphoma_free_event", "dose_cgy", "sex"):
        check(f"survival export has a {column} column", column in header)

    our_row = [ln for ln in lines[1:] if ln.startswith(f"{animal_label},")]
    if our_row:
        fields = dict(zip(header, our_row[0].split(",")))
        check("the test animal is marked as having died",
              fields.get("overall_event") == "1", str(fields.get("overall_event")))
        check("its lymphoma counts toward leukemia/lymphoma-free survival",
              fields.get("leukemia_lymphoma_free_event") == "1",
              str(fields.get("leukemia_lymphoma_free_event")))
        check("its lymphoma does not count as a solid tumour",
              fields.get("solid_tumor_free_event") == "0",
              str(fields.get("solid_tumor_free_event")))

    # --- permissions ------------------------------------------------------
    section("Permissions")
    r = await client.request(
        "POST", "/admin/users/add",
        {"username": "viewer1", "password": "viewer-password-1234",
         "role": "viewer", "full_name": "Read Only"},
        follow=False)
    check("an administrator can create an account", r.status == 303, f"status={r.status}")

    viewer = Client(app)
    r = await viewer.request(
        "POST", "/login",
        {"username": "viewer1", "password": "viewer-password-1234", "next": "/"},
        follow=False)
    check("the new account can sign in", r.status == 303, f"status={r.status}")

    r = await viewer.request("GET", "/animals")
    check("a viewer can read the animal list", r.status == 200, f"status={r.status}")

    r = await viewer.request("GET", "/admin/users")
    check("a viewer is refused the admin area", r.status == 403, f"status={r.status}")

    r = await viewer.request(
        "POST", f"/histopath/{animal_id}/findings/add",
        {"diagnosis_text": "Should not be saved", "organ": "Liver"}, follow=False)
    check("a viewer cannot record a diagnosis", r.status == 403, f"status={r.status}")

    with SessionLocal() as db:
        sneaked = db.query(models.HistopathFinding).filter(
            models.HistopathFinding.diagnosis_text == "Should not be saved").count()
        check("and nothing was written", sneaked == 0, f"{sneaked} rows")

    # --- audit trail -------------------------------------------------------
    section("Audit trail")
    with SessionLocal() as db:
        entries = db.query(models.AuditLog).count()
        actions = {a for (a,) in db.query(models.AuditLog.action).distinct()}
        check("changes were written to the audit log", entries > 10, f"{entries} entries")
        check("logins are logged", "login" in actions, str(actions))
        check("creations are logged", "create" in actions, str(actions))

    await client.shutdown()


def main() -> int:
    try:
        asyncio.run(run())
    except Exception:
        traceback.print_exc()
        FAILED.append("the run did not finish")
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)

    print("\n" + "=" * 62)
    if FAILED:
        print(f"  {PASSED} checks passed, {len(FAILED)} FAILED:")
        for name in FAILED:
            print(f"    - {name}")
        print("=" * 62)
        return 1
    print(f"  All {PASSED} checks passed.")
    print("=" * 62)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
