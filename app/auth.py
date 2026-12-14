"""Login, logout and change-password pages (shared by teachers and students)."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .security import login_required, safe_next

auth_bp = Blueprint("auth", __name__)


def find_user(db, role, identifier):
    """Teachers log in with email. Students log in with roll number or email."""
    if role == "teacher":
        return db.execute("SELECT * FROM teachers WHERE lower(email) = lower(?)", (identifier,)).fetchone()
    return db.execute(
        "SELECT * FROM students WHERE lower(roll_no) = lower(?) OR lower(email) = lower(?)",
        (identifier, identifier)).fetchone()


@auth_bp.route("/")
def index():
    if g.user:
        return redirect(url_for(f"{g.role}.dashboard"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for(f"{g.role}.dashboard"))

    role = request.form.get("role") or request.args.get("role") or "teacher"
    if role not in ("teacher", "student"):
        role = "teacher"

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        user = find_user(get_db(), role, identifier) if identifier and password else None

        if not identifier or not password:
            flash("Please enter your ID and password.", "danger")
        elif user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid ID or password.", "danger")  # same message for both: no user guessing
        else:
            session.clear()
            session["user_id"], session["role"] = user["id"], role
            session.permanent = True
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(safe_next(request.args.get("next")) or url_for(f"{role}.dashboard"))

    return render_template("login.html", role=role)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        if not check_password_hash(g.user["password_hash"], current):
            flash("Your current password is incorrect.", "danger")
        elif len(new) < 6:
            flash("The new password must be at least 6 characters.", "danger")
        elif new != confirm:
            flash("The new password and confirmation do not match.", "danger")
        else:
            table = "teachers" if g.role == "teacher" else "students"
            db = get_db()
            db.execute(f"UPDATE {table} SET password_hash = ? WHERE id = ?",
                       (generate_password_hash(new), g.user["id"]))
            db.commit()
            flash("Password changed successfully.", "success")
            return redirect(url_for(f"{g.role}.dashboard"))
    return render_template("change_password.html")
