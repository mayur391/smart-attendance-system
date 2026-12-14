"""Student pages (a student can only ever see their own data)."""
from flask import Blueprint, abort, g, render_template, request

from .db import get_db
from .security import require_role
from .services import exports, stats
from .utils import parse_date

bp = Blueprint("student", __name__, url_prefix="/student")
bp.before_request(require_role("student"))


def _me(db):
    """The logged-in student together with the class name."""
    return db.execute(
        "SELECT st.*, c.name AS class_name, c.department FROM students st "
        "JOIN classes c ON c.id = st.class_id WHERE st.id = ?", (g.user["id"],)).fetchone()


def _semester_scope(db):
    """Which semester is selected in the dropdown. Returns (options, selected_id_or_None)."""
    groups = stats.student_semesters(db, g.user["id"])
    options = [{"id": x["id"], "name": x["name"], "is_current": x["is_current"]} for x in groups]
    valid = {o["id"] for o in options}
    chosen = request.args.get("semester", "")
    if chosen == "all":
        return options, None
    if chosen.isdigit() and int(chosen) in valid:
        return options, int(chosen)
    current = next((o["id"] for o in options if o["is_current"]), None)
    return options, current  # default: the current semester (or all, if there is none)


@bp.route("/dashboard")
def dashboard():
    db = get_db()
    options, semester_id = _semester_scope(db)
    subjects = stats.student_subject_stats(db, g.user["id"], semester_id)
    summary = stats.summarize(subjects)
    trend = stats.student_monthly_trend(db, g.user["id"], semester_id)
    recent = stats.student_history(db, g.user["id"], semester_id=semester_id, limit=8)
    chart = {"labels": [s["code"] for s in subjects], "full": [s["name"] for s in subjects],
             "values": [s["percentage"] for s in subjects]}
    return render_template("student/dashboard.html", me=_me(db), options=options, semester_id=semester_id,
                           subjects=subjects, summary=summary, trend=trend, recent=recent, chart=chart)


@bp.route("/profile")
def profile():
    db = get_db()
    summary = stats.summarize(stats.student_subject_stats(db, g.user["id"]))
    return render_template("student/profile.html", me=_me(db), summary=summary)


@bp.route("/subjects")
def subjects():
    db = get_db()
    options, semester_id = _semester_scope(db)
    rows = stats.student_subject_stats(db, g.user["id"], semester_id)
    return render_template("student/subjects.html", options=options, semester_id=semester_id,
                           subjects=rows, summary=stats.summarize(rows))


def _history_filters(db):
    f = {"semester_id": request.args.get("semester_id", type=int),
         "subject_id": request.args.get("subject_id", type=int),
         "status": request.args.get("status", ""),
         "date_from": request.args.get("date_from", ""),
         "date_to": request.args.get("date_to", "")}
    d1, d2 = parse_date(f["date_from"]), parse_date(f["date_to"])
    rows = stats.student_history(db, g.user["id"], semester_id=f["semester_id"], subject_id=f["subject_id"],
                                 status=f["status"], date_from=d1.isoformat() if d1 else None,
                                 date_to=d2.isoformat() if d2 else None)
    return f, rows


@bp.route("/attendance")
def attendance():
    db = get_db()
    f, rows = _history_filters(db)
    all_subjects = stats.student_subject_stats(db, g.user["id"])
    semesters = stats.student_semesters(db, g.user["id"])
    present = sum(1 for r in rows if r["status"] == "Present")
    return render_template("student/attendance.html", f=f, rows=rows, subjects=all_subjects,
                           semesters=semesters, present=present, absent=len(rows) - present)


@bp.route("/attendance/export/<any(csv,pdf):fmt>")
def attendance_export(fmt):
    db = get_db()
    _, rows = _history_filters(db)
    return exports.student_history_report(fmt, _me(db), rows)


@bp.route("/semesters")
def semesters():
    db = get_db()
    return render_template("student/semesters.html", groups=stats.student_semesters(db, g.user["id"]))


@bp.route("/semesters/<int:semester_id>/export/<any(csv,pdf):fmt>")
def semester_export(semester_id, fmt):
    db = get_db()
    groups = [x for x in stats.student_semesters(db, g.user["id"]) if x["id"] == semester_id]
    if not groups:
        abort(404)
    return exports.student_report(fmt, _me(db), groups)
