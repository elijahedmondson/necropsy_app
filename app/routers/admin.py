"""Administration: users, study structure, import, subsets and the audit log."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from ..auth import ROLES, hash_password, log, require_admin
from ..config import BIOBANK_SATELLITE_PER_GROUP, DATA_DIR, ECHO_TARGET_PER_SEX_PER_GROUP
from ..database import get_db
from ..helpers import (
    csv_response,
    form_bool,
    form_float,
    form_int,
    form_str,
    paginate,
    render,
)
from ..importer import import_workbook
from ..models import Animal, AuditLog, Cohort, RadiationGroup, User
from ..protocol import SEXES

router = APIRouter(prefix="/admin")

UPLOAD_DIR = DATA_DIR / "imports"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


@router.get("")
def admin_home(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    counts = {
        "users": db.scalar(select(func.count()).select_from(User)) or 0,
        "animals": db.scalar(select(func.count()).select_from(Animal)) or 0,
        "groups": db.scalar(select(func.count()).select_from(RadiationGroup)) or 0,
        "cohorts": db.scalar(select(func.count()).select_from(Cohort)) or 0,
        "satellite": db.scalar(
            select(func.count()).select_from(Animal).where(Animal.biobank_satellite.is_(True))
        ) or 0,
        "echo": db.scalar(
            select(func.count()).select_from(Animal).where(Animal.echo_subset.is_(True))
        ) or 0,
        "audit": db.scalar(select(func.count()).select_from(AuditLog)) or 0,
    }
    return render(request, "admin/home.html", {"counts": counts})


# --------------------------------------------------------------------------
# Users
# --------------------------------------------------------------------------


@router.get("/users")
def user_list(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.scalars(select(User).order_by(User.username)).all()
    return render(request, "admin/users.html", {"users": users, "roles": ROLES})


@router.post("/users/add")
async def user_add(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    username = form_str(form, "username").lower()
    password = form_str(form, "password")
    role = form_str(form, "role") or "technician"

    if not username or not password:
        return RedirectResponse(
            "/admin/users?err=Give+a+username+and+a+password.", status_code=303
        )
    if len(password) < 10:
        return RedirectResponse(
            "/admin/users?err=Use+a+password+of+at+least+10+characters.", status_code=303
        )
    if role not in ROLES:
        return RedirectResponse("/admin/users?err=Unknown+role.", status_code=303)
    if db.scalar(select(User).where(User.username == username)):
        return RedirectResponse("/admin/users?err=That+username+is+taken.", status_code=303)

    new_user = User(
        username=username,
        full_name=form_str(form, "full_name"),
        email=form_str(form, "email"),
        initials=form_str(form, "initials")[:8],
        site=form_str(form, "site"),
        role=role,
        password_hash=hash_password(password),
        must_change_password=True,
    )
    db.add(new_user)
    db.flush()
    log(db, user, "create", "user", new_user.id, f"created {username} as {role}")
    db.commit()
    return RedirectResponse(
        f"/admin/users?msg=Account+{username}+created.+They+must+change+the+"
        f"password+at+first+sign+in.",
        status_code=303,
    )


@router.post("/users/{user_id}/update")
async def user_update(
    user_id: int,
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    target = db.get(User, user_id)
    if target is None:
        return RedirectResponse("/admin/users?err=No+such+account.", status_code=303)

    action = form_str(form, "action")

    if action == "toggle_active":
        if target.id == user.id:
            return RedirectResponse(
                "/admin/users?err=You+cannot+deactivate+your+own+account.", status_code=303
            )
        admins = db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True))
        ) or 0
        if target.role == "admin" and target.is_active and admins <= 1:
            return RedirectResponse(
                "/admin/users?err=That+is+the+last+active+administrator.", status_code=303
            )
        target.is_active = not target.is_active
        log(db, user, "update", "user", target.id,
            f"{'activated' if target.is_active else 'deactivated'} {target.username}")
        db.commit()
        return RedirectResponse("/admin/users?msg=Account+updated.", status_code=303)

    if action == "reset_password":
        password = form_str(form, "password")
        if len(password) < 10:
            return RedirectResponse(
                "/admin/users?err=Use+a+password+of+at+least+10+characters.", status_code=303
            )
        target.password_hash = hash_password(password)
        target.must_change_password = True
        log(db, user, "update", "user", target.id, f"reset password for {target.username}")
        db.commit()
        return RedirectResponse(
            "/admin/users?msg=Password+reset.+They+must+change+it+at+next+sign+in.",
            status_code=303,
        )

    role = form_str(form, "role")
    if role and role in ROLES:
        if (
            target.role == "admin"
            and role != "admin"
            and (db.scalar(
                select(func.count()).select_from(User).where(
                    User.role == "admin", User.is_active.is_(True)
                )
            ) or 0) <= 1
        ):
            return RedirectResponse(
                "/admin/users?err=That+is+the+last+administrator.", status_code=303
            )
        target.role = role
    target.full_name = form_str(form, "full_name")
    target.email = form_str(form, "email")
    target.initials = form_str(form, "initials")[:8]
    target.site = form_str(form, "site")
    log(db, user, "update", "user", target.id, f"updated {target.username}")
    db.commit()
    return RedirectResponse("/admin/users?msg=Account+updated.", status_code=303)


# --------------------------------------------------------------------------
# Study structure
# --------------------------------------------------------------------------


@router.get("/groups")
def group_list(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    groups = db.scalars(
        select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()
    counts = dict(
        db.execute(
            select(Animal.group_id, func.count()).group_by(Animal.group_id)
        ).all()
    )
    cohorts = db.scalars(select(Cohort).order_by(Cohort.name)).all()
    cohort_counts = dict(
        db.execute(
            select(Animal.cohort_id, func.count()).group_by(Animal.cohort_id)
        ).all()
    )
    return render(
        request,
        "admin/groups.html",
        {
            "groups": groups,
            "counts": counts,
            "cohorts": cohorts,
            "cohort_counts": cohort_counts,
        },
    )


@router.post("/groups/save")
async def group_save(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    group_id = form_int(form, "group_id")
    group = db.get(RadiationGroup, group_id) if group_id else None

    code = form_str(form, "code")
    if not code:
        return RedirectResponse("/admin/groups?err=Give+a+group+code.", status_code=303)

    if group is None:
        if db.scalar(select(RadiationGroup).where(RadiationGroup.code == code)):
            return RedirectResponse(
                "/admin/groups?err=That+group+code+already+exists.", status_code=303
            )
        group = RadiationGroup(code=code)
        db.add(group)

    group.code = code
    group.label = form_str(form, "label")
    group.radiation_type = form_str(form, "radiation_type")
    group.dose_cgy = form_float(form, "dose_cgy")
    group.dose_rate = form_str(form, "dose_rate") or "acute"
    group.facility = form_str(form, "facility")
    group.restraint_protocol = form_str(form, "restraint_protocol")
    group.is_control = form_bool(form, "is_control")
    group.target_n = form_int(form, "target_n")
    group.sort_order = form_int(form, "sort_order") or 100

    db.flush()
    log(db, user, "update", "radiation_group", group.id, group.code)
    db.commit()
    return RedirectResponse("/admin/groups?msg=Group+saved.", status_code=303)


@router.post("/cohorts/save")
async def cohort_save(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    cohort_id = form_int(form, "cohort_id")
    cohort = db.get(Cohort, cohort_id) if cohort_id else None
    name = form_str(form, "name")
    if not name:
        return RedirectResponse("/admin/groups?err=Give+the+cohort+a+name.", status_code=303)
    if cohort is None:
        if db.scalar(select(Cohort).where(Cohort.name == name)):
            return RedirectResponse(
                "/admin/groups?err=That+cohort+name+exists.", status_code=303
            )
        cohort = Cohort(name=name)
        db.add(cohort)
    cohort.name = name
    cohort.facility = form_str(form, "facility")
    cohort.description = form_str(form, "description")
    db.flush()
    log(db, user, "update", "cohort", cohort.id, cohort.name)
    db.commit()
    return RedirectResponse("/admin/groups?msg=Cohort+saved.", status_code=303)


# --------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------


@router.get("/import")
def import_form(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cohorts = db.scalars(select(Cohort).order_by(Cohort.name)).all()
    previous = sorted(UPLOAD_DIR.glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    return render(
        request,
        "admin/import.html",
        {"cohorts": cohorts, "previous": [p.name for p in previous[:10]], "report": None},
    )


@router.post("/import")
async def import_submit(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    upload = form.get("workbook")
    sheets_raw = form_str(form, "sheets") or "MALES ,FEMALES"
    cohort_name = form_str(form, "cohort_name") or "NSRL / BNL 2026"
    dry_run = form_bool(form, "dry_run")

    path: Path | None = None
    if isinstance(upload, UploadFile) and upload.filename:
        if not upload.filename.lower().endswith((".xlsx", ".xlsm")):
            return RedirectResponse(
                "/admin/import?err=Upload+an+.xlsx+file.", status_code=303
            )
        data = await upload.read()
        if len(data) > MAX_UPLOAD_BYTES:
            return RedirectResponse(
                "/admin/import?err=That+file+is+larger+than+50+MB.", status_code=303
            )
        stamp = date.today().isoformat()
        safe = "".join(c for c in Path(upload.filename).name if c.isalnum() or c in "._- ")
        path = UPLOAD_DIR / f"{stamp}_{safe}"
        path.write_bytes(data)
    else:
        existing = form_str(form, "existing_file")
        if existing:
            candidate = UPLOAD_DIR / existing
            if candidate.exists() and candidate.parent == UPLOAD_DIR:
                path = candidate

    if path is None:
        return RedirectResponse(
            "/admin/import?err=Choose+a+workbook+to+import.", status_code=303
        )

    sheets = tuple(s for s in (part.strip() for part in sheets_raw.split(",")) if s)
    try:
        report = import_workbook(
            db, path, sheets=sheets, cohort_name=cohort_name, dry_run=dry_run
        )
    except Exception as exc:  # noqa: BLE001 - surfaced to the admin
        db.rollback()
        return render(
            request,
            "admin/import.html",
            {
                "cohorts": db.scalars(select(Cohort).order_by(Cohort.name)).all(),
                "previous": [],
                "report": None,
                "error": f"The import failed: {exc}",
            },
            status_code=400,
        )

    if not dry_run:
        log(
            db,
            user,
            "import",
            "animals",
            path.name,
            f"{report.created} created, {report.updated} updated from {path.name}",
        )
        db.commit()

    cohorts = db.scalars(select(Cohort).order_by(Cohort.name)).all()
    return render(
        request,
        "admin/import.html",
        {
            "cohorts": cohorts,
            "previous": [],
            "report": report,
            "dry_run": dry_run,
            "source": path.name,
        },
    )


# --------------------------------------------------------------------------
# Subsets
# --------------------------------------------------------------------------


@router.get("/subsets")
def subsets_page(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    # Counted with separate filtered queries and keyed in Python, because
    # SQLite has no CONCAT function and summing a boolean is not portable.
    def _counts(condition) -> dict[str, int]:
        rows = db.execute(
            select(Animal.group_id, Animal.sex, func.count())
            .where(condition)
            .group_by(Animal.group_id, Animal.sex)
        ).all()
        return {f"{group_id or 0}|{sex}": count for group_id, sex, count in rows}

    satellite_counts = _counts(Animal.biobank_satellite.is_(True))
    echo_counts = _counts(Animal.echo_subset.is_(True))
    alive_counts = _counts(Animal.status == "alive")

    groups = db.scalars(
        select(RadiationGroup).order_by(RadiationGroup.sort_order, RadiationGroup.code)
    ).all()

    table = []
    for group in groups:
        for sex in SEXES:
            key = f"{group.id}|{sex}"
            table.append(
                {
                    "group": group,
                    "sex": sex,
                    "alive": alive_counts.get(key, 0),
                    "satellite": satellite_counts.get(key, 0),
                    "echo": echo_counts.get(key, 0),
                }
            )

    return render(
        request,
        "admin/subsets.html",
        {
            "table": table,
            "satellite_target": BIOBANK_SATELLITE_PER_GROUP,
            "echo_target": ECHO_TARGET_PER_SEX_PER_GROUP,
        },
    )


@router.post("/subsets/assign")
async def subsets_assign(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    which = form_str(form, "which")  # satellite | echo
    mode = form_str(form, "mode")  # manual | auto | clear
    if which not in ("satellite", "echo"):
        return RedirectResponse("/admin/subsets?err=Unknown+subset.", status_code=303)

    column = Animal.biobank_satellite if which == "satellite" else Animal.echo_subset
    attribute = "biobank_satellite" if which == "satellite" else "echo_subset"
    label = "biobank satellite" if which == "satellite" else "echocardiography"

    if mode == "manual":
        raw = form_str(form, "mouse_ids")
        action = form_str(form, "action") or "add"
        ids = [int(t) for t in raw.replace(",", " ").split() if t.isdigit()]
        if not ids:
            return RedirectResponse("/admin/subsets?err=List+some+mouse+IDs.", status_code=303)
        animals = db.scalars(select(Animal).where(Animal.mouse_id.in_(ids))).all()
        for animal in animals:
            setattr(animal, attribute, action == "add")
        missing = sorted(set(ids) - {a.mouse_id for a in animals})
        log(db, user, "update", f"{which}_subset", "", f"{action} {len(animals)} animal(s)")
        db.commit()
        message = f"msg={len(animals)}+animal(s)+updated+for+the+{label}+subset."
        if missing:
            message += "&err=Not+found:+" + "+".join(str(m) for m in missing[:10])
        return RedirectResponse(f"/admin/subsets?{message}", status_code=303)

    if mode == "clear":
        animals = db.scalars(select(Animal).where(column.is_(True))).all()
        for animal in animals:
            setattr(animal, attribute, False)
        log(db, user, "update", f"{which}_subset", "", f"cleared {len(animals)}")
        db.commit()
        return RedirectResponse(
            f"/admin/subsets?msg=Cleared+the+{label}+subset+({len(animals)}+animal(s)).",
            status_code=303,
        )

    # auto: top up each group and sex to the target from the oldest living mice
    target = form_int(form, "target") or (
        BIOBANK_SATELLITE_PER_GROUP if which == "satellite" else ECHO_TARGET_PER_SEX_PER_GROUP
    )
    groups = db.scalars(select(RadiationGroup)).all()
    added = 0
    for group in groups:
        for sex in SEXES:
            have = db.scalar(
                select(func.count())
                .select_from(Animal)
                .where(Animal.group_id == group.id, Animal.sex == sex, column.is_(True))
            ) or 0
            need = target - have
            if need <= 0:
                continue
            candidates = db.scalars(
                select(Animal)
                .where(
                    Animal.group_id == group.id,
                    Animal.sex == sex,
                    Animal.status == "alive",
                    column.is_(False),
                )
                .order_by(Animal.dob, Animal.mouse_id)
                .limit(need)
            ).all()
            for animal in candidates:
                setattr(animal, attribute, True)
                added += 1

    log(db, user, "update", f"{which}_subset", "", f"auto-assigned {added}")
    db.commit()
    return RedirectResponse(
        f"/admin/subsets?msg={added}+animal(s)+added+to+the+{label}+subset.",
        status_code=303,
    )


# --------------------------------------------------------------------------
# Audit log
# --------------------------------------------------------------------------


@router.get("/audit")
def audit_page(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    params = request.query_params
    stmt = select(AuditLog)
    search = (params.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                AuditLog.username.ilike(like),
                AuditLog.entity.ilike(like),
                AuditLog.summary.ilike(like),
                AuditLog.entity_id.ilike(like),
            )
        )
    action = params.get("action")
    if action:
        stmt = stmt.where(AuditLog.action == action)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pager = paginate(total, int(params.get("page") or 1), 100)
    entries = db.scalars(
        stmt.order_by(AuditLog.timestamp.desc())
        .offset(pager["offset"])
        .limit(100)
    ).all()

    actions = [
        a for (a,) in db.execute(select(AuditLog.action).distinct().order_by(AuditLog.action)).all()
    ]

    return render(
        request,
        "admin/audit.html",
        {"entries": entries, "pager": pager, "params": params, "actions": actions},
    )


@router.get("/audit.csv")
def audit_export(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            AuditLog.timestamp,
            AuditLog.username,
            AuditLog.action,
            AuditLog.entity,
            AuditLog.entity_id,
            AuditLog.summary,
        ).order_by(AuditLog.timestamp)
    ).all()
    header = ["timestamp", "username", "action", "entity", "entity_id", "summary"]
    return csv_response("audit_log.csv", header, rows)
