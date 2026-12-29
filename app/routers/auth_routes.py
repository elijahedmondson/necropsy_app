"""Sign in, sign out and password change."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import (
    authenticate,
    current_user,
    hash_password,
    issue_session,
    log,
    verify_password,
)
from ..config import SESSION_COOKIE, SESSION_MAX_AGE
from ..database import get_db
from ..helpers import render
from ..models import User

router = APIRouter()


@router.get("/login")
def login_form(request: Request, next: str = "/"):
    if getattr(request.state, "user", None):
        return RedirectResponse(next or "/", status_code=303)
    return render(request, "login.html", {"next_url": next, "username": ""})


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
    db: Session = Depends(get_db),
):
    user = authenticate(db, username, password)
    if not user:
        return render(
            request,
            "login.html",
            {
                "next_url": next,
                "error": "That username and password did not match an active account.",
                "username": username,
            },
            status_code=401,
        )
    user.last_login = datetime.now(timezone.utc)
    log(db, user, "login", "user", user.id, f"{user.username} signed in")
    db.commit()

    target = next if next and next.startswith("/") else "/"
    if user.must_change_password:
        target = "/account/password?msg=Please+set+a+new+password+before+continuing."
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        issue_session(user),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return response


@router.get("/logout")
@router.post("/logout")
def logout():
    response = RedirectResponse("/login?msg=You+have+been+signed+out.", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


@router.get("/account")
def account(request: Request, user: User = Depends(current_user)):
    return render(request, "account.html", {"account": user})


@router.get("/account/password")
def password_form(request: Request, user: User = Depends(current_user)):
    return render(request, "password.html", {"account": user})


@router.post("/account/password")
def password_submit(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    def fail(message: str):
        return render(
            request, "password.html", {"account": user, "error": message}, status_code=400
        )

    if not user.must_change_password and not verify_password(
        current_password, user.password_hash
    ):
        return fail("Your current password was not correct.")
    if new_password != confirm_password:
        return fail("The two new passwords did not match.")
    if len(new_password) < 10:
        return fail("Please choose a password of at least 10 characters.")
    if current_password and new_password == current_password:
        return fail("The new password must differ from the current one.")

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    log(db, user, "update", "user", user.id, "changed own password")
    db.commit()
    return RedirectResponse("/?msg=Your+password+has+been+updated.", status_code=303)


@router.post("/account/profile")
def profile_submit(
    full_name: str = Form(""),
    email: str = Form(""),
    initials: str = Form(""),
    site: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    user.full_name = full_name.strip()
    user.email = email.strip()
    user.initials = initials.strip()[:8]
    user.site = site.strip()
    log(db, user, "update", "user", user.id, "updated own profile")
    db.commit()
    return RedirectResponse("/account?msg=Profile+saved.", status_code=303)
