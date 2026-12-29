"""Shared helpers for request handling and templates."""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any, Iterable, Mapping, Sequence

from fastapi import Request
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates

from .config import BASE_DIR, STUDY_NAME, STUDY_SHORT
from . import protocol

templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))


# --------------------------------------------------------------------------
# Form value coercion
# --------------------------------------------------------------------------


def form_str(form: Mapping[str, Any], key: str, default: str = "") -> str:
    value = form.get(key)
    if value is None:
        return default
    return str(value).strip()


def form_int(form: Mapping[str, Any], key: str) -> int | None:
    raw = form_str(form, key)
    if raw == "":
        return None
    try:
        return int(float(raw))
    except ValueError:
        return None


def form_float(form: Mapping[str, Any], key: str) -> float | None:
    raw = form_str(form, key).replace(",", "")
    if raw == "":
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def form_bool(form: Mapping[str, Any], key: str) -> bool:
    value = form.get(key)
    if value is None:
        return False
    return str(value).lower() in ("1", "true", "on", "yes")


def form_date(form: Mapping[str, Any], key: str) -> date | None:
    raw = form_str(form, key)
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


# --------------------------------------------------------------------------
# Template rendering
# --------------------------------------------------------------------------


def _fmt_date(value: date | datetime | None, fmt: str = "%d %b %Y") -> str:
    if value is None:
        return ""
    return value.strftime(fmt)


def _fmt_number(value: float | int | None, places: int = 2) -> str:
    if value is None:
        return ""
    if isinstance(value, int) or float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.{places}f}"


def _yes_no(value: Any) -> str:
    if value is None:
        return ""
    return "Yes" if value else "No"


templates.env.filters["fmt_date"] = _fmt_date
templates.env.filters["fmt_number"] = _fmt_number
templates.env.filters["yes_no"] = _yes_no
templates.env.globals["study_name"] = STUDY_NAME
templates.env.globals["study_short"] = STUDY_SHORT
templates.env.globals["protocol"] = protocol
templates.env.globals["today"] = date.today


def render(
    request: Request,
    template: str,
    context: dict[str, Any] | None = None,
    status_code: int = 200,
):
    data: dict[str, Any] = {"request": request}
    user = getattr(request.state, "user", None)
    data["user"] = user
    flash = request.query_params.get("msg")
    error = request.query_params.get("err")
    data["flash"] = flash
    data["error"] = error
    if context:
        data.update(context)
    # Keyword arguments on purpose. Starlette 1.0 removed the positional
    # (name, context) form, and passing them positionally there is read as
    # (request, name) instead, which fails deep inside Jinja's template cache.
    # The keyword form works on Starlette 0.29 through 1.x alike.
    return templates.TemplateResponse(
        request=request, name=template, context=data, status_code=status_code
    )


# --------------------------------------------------------------------------
# CSV export
# --------------------------------------------------------------------------


def csv_response(
    filename: str, header: Sequence[str], rows: Iterable[Sequence[Any]]
) -> Response:
    """Build a CSV download.

    A plain Response rather than a StreamingResponse: the whole file is
    assembled in memory anyway, so streaming buys nothing and only adds a race
    between the body and Starlette's disconnect listener.

    Encoded as UTF-8 with a byte order mark, because Excel on Windows
    misreads plain UTF-8 and these files carry group codes such as
    gamma-75 and CTRL-0 with non-ASCII characters in them.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if cell is None else cell for cell in row])
    return Response(
        content=buffer.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def paginate(total: int, page: int, per_page: int) -> dict[str, int]:
    pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, pages))
    return {
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "total": total,
        "offset": (page - 1) * per_page,
        "has_prev": page > 1,
        "has_next": page < pages,
    }
