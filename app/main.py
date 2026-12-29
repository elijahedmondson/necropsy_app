"""Application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import NotAuthenticated, current_user_optional
from .bootstrap import bootstrap
from .config import BASE_DIR, PHOTO_DIR, STUDY_NAME
from .database import SessionLocal
from .helpers import render
from .routers import (
    admin,
    animals,
    auth_routes,
    dashboard,
    echo,
    histopath,
    monitoring,
    necropsy,
    reports,
    samples,
)

log = logging.getLogger("necropsy")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create tables, seed the vocabulary and the first administrator.

    A lifespan handler rather than @app.on_event, which recent FastAPI
    releases removed.
    """
    created = bootstrap()
    if created:
        username, password = created
        print(
            "\n" + "=" * 68
            + "\n  First run: administrator account created\n"
            + f"    username: {username}\n"
            + f"    password: {password}\n"
            + "  Change this password after signing in.\n"
            + "=" * 68 + "\n"
        )
    yield


app = FastAPI(title=STUDY_NAME, docs_url=None, redoc_url=None, lifespan=lifespan)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")
app.mount("/photos", StaticFiles(directory=str(PHOTO_DIR)), name="photos")


@app.middleware("http")
async def attach_user(request: Request, call_next):
    """Make the signed-in user available to templates on every request."""
    request.state.user = None
    db = SessionLocal()
    try:
        request.state.user = current_user_optional(request, db)
    except Exception:  # pragma: no cover - never block a request on this
        request.state.user = None
    finally:
        db.close()
    return await call_next(request)


@app.exception_handler(NotAuthenticated)
async def _not_authenticated(request: Request, exc: NotAuthenticated):
    nxt = request.url.path
    if request.url.query:
        nxt = f"{nxt}?{request.url.query}"
    return RedirectResponse(f"/login?next={nxt}", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return render(request, "error.html", {"code": 404, "message": "Page not found."}, 404)
    if exc.status_code == 403:
        return render(
            request,
            "error.html",
            {"code": 403, "message": exc.detail or "Access denied."},
            403,
        )
    return render(
        request,
        "error.html",
        {"code": exc.status_code, "message": exc.detail or "Something went wrong."},
        exc.status_code,
    )


app.include_router(auth_routes.router)
app.include_router(dashboard.router)
app.include_router(animals.router)
app.include_router(monitoring.router)
app.include_router(necropsy.router)
app.include_router(samples.router)
app.include_router(histopath.router)
app.include_router(echo.router)
app.include_router(reports.router)
app.include_router(admin.router)


@app.get("/healthz", response_class=HTMLResponse, include_in_schema=False)
def healthz() -> str:
    return "ok"
