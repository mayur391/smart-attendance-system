"""Login helpers, role checks and CSRF protection."""
import secrets
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for

from .db import get_db


# ---------------------------------------------------------------- CSRF ------
def csrf_token():
    """Return the per-session CSRF token (used inside every <form>)."""
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def protect_csrf():
    """Reject POST requests that do not carry the session's CSRF token."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRFToken") or ""
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
            abort(400, "Your session expired or the form was invalid. Please go back, reload the page and try again.")


# ------------------------------------------------------------- sessions -----
def load_user():
    """Runs before every request: put the logged-in user (if any) in g.user."""
    g.user, g.role = None, None
    user_id, role = session.get("user_id"), session.get("role")
    if user_id and role in ("teacher", "student"):
        table = "teachers" if role == "teacher" else "students"  # fixed names only
        row = get_db().execute(f"SELECT * FROM {table} WHERE id = ?", (user_id,)).fetchone()
        if row:
            g.user, g.role = row, role
        else:
            session.clear()


def safe_next(target):
    """Only allow redirects to paths inside this site (prevents open redirects)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


def login_required(view):
    """Any logged-in user (teacher or student)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def require_role(role):
    """Build a before_request function that only lets one role into a blueprint."""
    def check():
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if g.role != role:
            abort(403)
    return check
