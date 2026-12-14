"""Teacher / admin pages."""
import sqlite3
from datetime import date

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, url_for)
from werkzeug.security import generate_password_hash

from .db import get_db
from .security import require_role
from .services import emailer, exports, stats
from .utils import parse_date, validate_student_form

bp = Blueprint("teacher", __name__, url_prefix="/teacher")
bp.before_request(require_role("teacher"))  # every page below needs a teacher login


def _classes():
    return get_db().execute("SELECT * FROM classes ORDER BY name").fetchall()


# ============================================================ dashboard =====
@bp.route("/dashboard")
def dashboard():
    data = stats.teacher_dashboard(get_db(), date.today().isoformat())
    return render_template("teacher/dashboard.html", **data)


# ============================================================== students ====
@bp.route("/students")
def students():
    db = get_db()
    q = request.args.get("q", "").strip()
    class_id = request.args.get("class_id", type=int)
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = db.execute(
        r"""
        SELECT st.*, c.name AS class_name,
          (SELECT COUNT(*) FROM attendance a WHERE a.student_id = st.id) AS total,
          (SELECT COUNT(*) FROM attendance a WHERE a.student_id = st.id AND a.status = 'Present') AS present
        FROM students st JOIN classes c ON c.id = st.class_id
        WHERE (st.name LIKE :q ESCAPE '\' OR st.roll_no LIKE :q ESCAPE '\')
          AND (:cid IS NULL OR st.class_id = :cid)
        ORDER BY c.name, st.roll_no
        """,
        {"q": like, "cid": class_id},
    ).fetchall()
    items = [dict(r, percentage=stats.percentage(r["present"], r["total"])) for r in rows]
    return render_template("teacher/students.html", students=items, classes=_classes(), q=q, class_id=class_id)


@bp.route("/students/add", methods=["GET", "POST"])
def student_add():
    db = get_db()
    form = {}
    if request.method == "POST":
        form, errors = validate_student_form(db, request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            db.execute(
                "INSERT INTO students (name, roll_no, class_id, email, parent_email, password_hash) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (form["name"], form["roll_no"], form["class_id"], form["email"], form["parent_email"],
                 generate_password_hash(form["password"])))
            db.commit()
            flash(f"Student {form['name']} registered successfully.", "success")
            return redirect(url_for("teacher.students"))
    return render_template("teacher/student_form.html", student=form, classes=_classes(), editing=False)


@bp.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
def student_edit(student_id):
    db = get_db()
    student = db.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    if student is None:
        abort(404)
    form = dict(student)
    if request.method == "POST":
        form, errors = validate_student_form(db, request.form, student_id)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            db.execute("UPDATE students SET name=?, roll_no=?, class_id=?, email=?, parent_email=? WHERE id=?",
                       (form["name"], form["roll_no"], form["class_id"], form["email"],
                        form["parent_email"], student_id))
            if form["password"]:
                db.execute("UPDATE students SET password_hash = ? WHERE id = ?",
                           (generate_password_hash(form["password"]), student_id))
            db.commit()
            flash("Student details updated.", "success")
            return redirect(url_for("teacher.students"))
    form["id"] = student_id
    return render_template("teacher/student_form.html", student=form, classes=_classes(), editing=True)


@bp.route("/students/<int:student_id>/delete", methods=["POST"])
def student_delete(student_id):
    db = get_db()
    student = db.execute("SELECT name FROM students WHERE id = ?", (student_id,)).fetchone()
    if student is None:
        abort(404)
    db.execute("DELETE FROM students WHERE id = ?", (student_id,))  # attendance rows are removed too
    db.commit()
    flash(f"Student {student['name']} and their attendance records were deleted.", "success")
    return redirect(url_for("teacher.students"))


def _student_with_class(db, student_id):
    student = db.execute(
        "SELECT st.*, c.name AS class_name FROM students st JOIN classes c ON c.id = st.class_id "
        "WHERE st.id = ?", (student_id,)).fetchone()
    if student is None:
        abort(404)
    return student


@bp.route("/students/<int:student_id>")
def student_detail(student_id):
    db = get_db()
    student = _student_with_class(db, student_id)
    groups = stats.student_semesters(db, student_id)
    overall = stats.summarize([s for g_ in groups for s in g_["subjects"]])
    history = stats.student_history(db, student_id, limit=60)
    return render_template("teacher/student_detail.html", student=student, groups=groups,
                           overall=overall, history=history)


@bp.route("/students/<int:student_id>/export/<any(csv,pdf):fmt>")
def student_export(student_id, fmt):
    db = get_db()
    student = _student_with_class(db, student_id)
    groups = stats.student_semesters(db, student_id)
    return exports.student_report(fmt, student, groups)


# ====================================================== mark attendance =====
def _load_session(db, class_id, subject_id, day, period):
    """Students of the class + any attendance already saved for this session."""
    students_ = db.execute("SELECT id, name, roll_no FROM students WHERE class_id = ? ORDER BY roll_no",
                           (class_id,)).fetchall()
    existing = {r["student_id"]: r["status"] for r in db.execute(
        "SELECT student_id, status FROM attendance "
        "WHERE subject_id = ? AND attendance_date = ? AND period = ?", (subject_id, day, period))}
    return students_, existing


@bp.route("/attendance/mark", methods=["GET", "POST"])
def mark_attendance():
    db = get_db()

    if request.method == "POST":
        class_id = request.form.get("class_id", type=int)
        subject_id = request.form.get("subject_id", type=int)
        period = request.form.get("period", type=int) or 0
        day = parse_date(request.form.get("date"))
        back = url_for("teacher.mark_attendance", class_id=class_id, subject_id=subject_id,
                       date=request.form.get("date"), period=period)

        subject = db.execute("SELECT * FROM subjects WHERE id = ? AND class_id = ?",
                             (subject_id, class_id)).fetchone()
        if subject is None:
            flash("Please select a valid class and subject.", "danger")
            return redirect(url_for("teacher.mark_attendance"))
        if day is None or day > date.today():
            flash("Please choose a valid date (it cannot be in the future).", "danger")
            return redirect(back)
        if not 1 <= period <= 10:
            flash("Period must be between 1 and 10.", "danger")
            return redirect(back)

        students_, existing = _load_session(db, class_id, subject_id, day.isoformat(), period)
        if not students_:
            flash("This class has no students yet.", "warning")
            return redirect(back)

        marks = {}
        for st in students_:
            status = request.form.get(f"status_{st['id']}")
            if status not in ("Present", "Absent"):
                flash(f"Please mark {st['name']} as Present or Absent.", "danger")
                return redirect(back)
            marks[st["id"]] = status

        # INSERT, or UPDATE if this student/subject/date/period already exists -> no duplicates ever
        db.executemany(
            """
            INSERT INTO attendance (student_id, class_id, subject_id, attendance_date, period, status, marked_by)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (student_id, subject_id, attendance_date, period)
            DO UPDATE SET status = excluded.status, marked_by = excluded.marked_by,
                          updated_at = CURRENT_TIMESTAMP
            """,
            [(sid, class_id, subject_id, day.isoformat(), period, status, g.user["id"])
             for sid, status in marks.items()])
        db.commit()

        present = sum(1 for s in marks.values() if s == "Present")
        verb = "updated" if existing else "saved"
        flash(f"Attendance {verb} for {subject['name']} on {day.strftime('%d %b %Y')} (period {period}): "
              f"{present} present, {len(marks) - present} absent.", "success")
        return redirect(back)

    # ---- GET: show the selection form and (when chosen) the student list ----
    class_id = request.args.get("class_id", type=int)
    subject_id = request.args.get("subject_id", type=int)
    period = request.args.get("period", type=int) or 1
    day = parse_date(request.args.get("date")) or date.today()

    subjects = [dict(r) for r in db.execute(
        "SELECT id, code, name, class_id FROM subjects ORDER BY name").fetchall()]
    roster, existing, subject = [], {}, None
    if class_id and subject_id:
        subject = db.execute("SELECT * FROM subjects WHERE id = ? AND class_id = ?",
                             (subject_id, class_id)).fetchone()
        if subject is None:
            flash("That subject does not belong to the selected class.", "warning")
        else:
            roster, existing = _load_session(db, class_id, subject_id, day.isoformat(), period)
    return render_template("teacher/mark_attendance.html", classes=_classes(), subjects=subjects,
                           class_id=class_id, subject_id=subject_id, subject=subject, day=day.isoformat(),
                           period=period, roster=roster, existing=existing)


# ======================================================== daily records =====
def _record_filters():
    """Read the filter fields shared by the records page and its exports."""
    if "date" in request.args:
        day = parse_date(request.args.get("date"))
    else:
        day = date.today()  # first visit: show today
    return {"date": day.isoformat() if day else None,
            "class_id": request.args.get("class_id", type=int),
            "subject_id": request.args.get("subject_id", type=int)}


_WHERE = ("(:date IS NULL OR a.attendance_date = :date) AND (:cid IS NULL OR a.class_id = :cid) "
          "AND (:sid IS NULL OR a.subject_id = :sid)")


@bp.route("/attendance/records")
def records():
    db = get_db()
    f = _record_filters()
    params = {"date": f["date"], "cid": f["class_id"], "sid": f["subject_id"]}
    sessions = db.execute(
        f"""
        SELECT a.attendance_date, a.period, a.subject_id, a.class_id, sub.code AS subject_code,
               sub.name AS subject_name, c.name AS class_name,
               COUNT(*) AS total, SUM(a.status = 'Present') AS present
        FROM attendance a
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN classes c ON c.id = a.class_id
        WHERE {_WHERE}
        GROUP BY a.subject_id, a.attendance_date, a.period
        ORDER BY a.attendance_date DESC, a.period, c.name
        LIMIT 200
        """, params).fetchall()

    details = {}
    if f["date"]:  # student-level detail only when looking at a single day
        for r in db.execute(
            f"""
            SELECT a.subject_id, a.attendance_date, a.period, a.status, st.name, st.roll_no
            FROM attendance a JOIN students st ON st.id = a.student_id
            WHERE {_WHERE} ORDER BY st.roll_no
            """, params):
            details.setdefault((r["subject_id"], r["attendance_date"], r["period"]), []).append(r)

    items = [dict(s, percentage=stats.percentage(s["present"], s["total"]),
                  students=details.get((s["subject_id"], s["attendance_date"], s["period"]), []))
             for s in sessions]
    subjects = db.execute("SELECT id, code, name, class_id FROM subjects ORDER BY name").fetchall()
    return render_template("teacher/records.html", sessions=items, classes=_classes(), subjects=subjects,
                           f=f, limit_hit=len(sessions) == 200)


@bp.route("/attendance/records/export/<any(csv,pdf):fmt>")
def records_export(fmt):
    db = get_db()
    f = _record_filters()
    rows = db.execute(
        f"""
        SELECT a.attendance_date, a.period, c.name AS class_name, sub.code AS subject_code,
               sub.name AS subject_name, st.roll_no, st.name AS student_name, a.status
        FROM attendance a
        JOIN students st ON st.id = a.student_id
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN classes c ON c.id = a.class_id
        WHERE {_WHERE}
        ORDER BY a.attendance_date DESC, a.period, c.name, st.roll_no
        """, {"date": f["date"], "cid": f["class_id"], "sid": f["subject_id"]}).fetchall()
    text = f"Date: {f['date'] or 'all dates'}"
    return exports.session_rows_report(fmt, "Daily Attendance Report", rows, text)


@bp.route("/attendance/delete-session", methods=["POST"])
def session_delete():
    db = get_db()
    subject_id = request.form.get("subject_id", type=int)
    day = parse_date(request.form.get("date"))
    period = request.form.get("period", type=int)
    if subject_id is None or day is None or period is None:
        abort(400)
    cur = db.execute("DELETE FROM attendance WHERE subject_id = ? AND attendance_date = ? AND period = ?",
                     (subject_id, day.isoformat(), period))
    db.commit()
    flash(f"Deleted the attendance session ({cur.rowcount} student records).", "success")
    return redirect(url_for("teacher.records", date=day.isoformat()))


# ======================================================= semester reports ===
def _report_context(db):
    classes = _classes()
    semesters = db.execute("SELECT * FROM semesters ORDER BY start_date DESC").fetchall()
    class_id = request.values.get("class_id", type=int)
    semester_id = request.values.get("semester_id", type=int)
    class_row = next((c for c in classes if c["id"] == class_id), classes[0] if classes else None)
    default_sem = stats.current_semester_id(db) or (semesters[0]["id"] if semesters else None)
    semester_row = next((s for s in semesters if s["id"] == semester_id),
                        next((s for s in semesters if s["id"] == default_sem), None))
    report = stats.class_report(db, class_row["id"], semester_row["id"]) if class_row and semester_row else None
    return classes, semesters, class_row, semester_row, report


@bp.route("/reports")
def reports():
    classes, semesters, class_row, semester_row, report = _report_context(get_db())
    return render_template("teacher/reports.html", classes=classes, semesters=semesters,
                           class_row=class_row, semester_row=semester_row, report=report,
                           demo_mode=emailer.is_demo_mode(current_app.config))


@bp.route("/reports/export/<any(csv,pdf):fmt>")
def reports_export(fmt):
    _, _, class_row, semester_row, report = _report_context(get_db())
    if report is None:
        abort(404)
    return exports.class_semester_report(fmt, class_row, semester_row, report)


@bp.route("/reports/send", methods=["POST"])
def reports_send():
    db = get_db()
    _, _, class_row, semester_row, report = _report_context(db)
    if report is None:
        abort(404)
    student_id = request.form.get("student_id", type=int)  # empty = whole class
    chosen = [s for s in report["students"] if student_id is None or s["id"] == student_id]
    if not chosen:
        flash("No students to send reports to.", "warning")
    else:
        counts = emailer.send_semester_reports(db, semester_row, class_row["name"], chosen, g.user["name"])
        if counts["demo"]:
            flash(f"DEMO MODE: {counts['demo']} report email(s) were generated for {len(chosen)} student(s) "
                  f"but not sent (SMTP is not configured). Open the Email Log to see them.", "info")
        if counts["sent"]:
            flash(f"{counts['sent']} report email(s) sent successfully.", "success")
        if counts["failed"]:
            flash(f"{counts['failed']} email(s) failed. Check the Email Log for the reason.", "danger")
    return redirect(url_for("teacher.reports", class_id=class_row["id"], semester_id=semester_row["id"]))


# ============================================================ email log =====
@bp.route("/emails")
def emails():
    rows = get_db().execute("SELECT id, student_name, semester_name, recipient, recipient_type, subject, "
                            "status, created_at FROM email_logs ORDER BY id DESC LIMIT 300").fetchall()
    return render_template("teacher/emails.html", emails=rows, demo_mode=emailer.is_demo_mode(current_app.config))


@bp.route("/emails/<int:email_id>")
def email_view(email_id):
    row = get_db().execute("SELECT * FROM email_logs WHERE id = ?", (email_id,)).fetchone()
    if row is None:
        abort(404)
    return render_template("teacher/email_view.html", mail=row)


# ============================================================== setup =======
@bp.route("/setup")
def setup():
    db = get_db()
    classes = db.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM students s WHERE s.class_id = c.id) AS students, "
        "(SELECT COUNT(*) FROM subjects s WHERE s.class_id = c.id) AS subjects FROM classes c ORDER BY c.name"
    ).fetchall()
    semesters = db.execute("SELECT * FROM semesters ORDER BY start_date DESC").fetchall()
    subjects = db.execute(
        "SELECT sub.*, c.name AS class_name, sem.name AS semester_name FROM subjects sub "
        "JOIN classes c ON c.id = sub.class_id JOIN semesters sem ON sem.id = sub.semester_id "
        "ORDER BY sem.start_date DESC, c.name, sub.code").fetchall()
    return render_template("teacher/setup.html", classes=classes, semesters=semesters, subjects=subjects)


def _delete_guarded(sql, params, what):
    """Delete a row; show a friendly message if other data still depends on it."""
    db = get_db()
    try:
        db.execute(sql, params)
        db.commit()
        flash(f"{what} deleted.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash(f"Cannot delete this {what.lower()} because other records (students, subjects or "
              f"attendance) still use it.", "danger")
    return redirect(url_for("teacher.setup"))


@bp.route("/setup/class/add", methods=["POST"])
def class_add():
    name = " ".join(request.form.get("name", "").split())
    department = " ".join(request.form.get("department", "").split())
    if not 1 <= len(name) <= 40:
        flash("Class name is required (max 40 characters).", "danger")
    else:
        db = get_db()
        try:
            db.execute("INSERT INTO classes (name, department) VALUES (?, ?)", (name, department[:80]))
            db.commit()
            flash(f"Class {name} added.", "success")
        except sqlite3.IntegrityError:
            flash(f"A class named {name} already exists.", "danger")
    return redirect(url_for("teacher.setup"))


@bp.route("/setup/class/<int:class_id>/delete", methods=["POST"])
def class_delete(class_id):
    return _delete_guarded("DELETE FROM classes WHERE id = ?", (class_id,), "Class")


@bp.route("/setup/semester/add", methods=["POST"])
def semester_add():
    name = " ".join(request.form.get("name", "").split())
    start, end = parse_date(request.form.get("start_date")), parse_date(request.form.get("end_date"))
    if not 1 <= len(name) <= 40 or start is None or end is None:
        flash("Semester name, start date and end date are required.", "danger")
    elif end < start:
        flash("The end date cannot be before the start date.", "danger")
    else:
        db = get_db()
        make_current = 1 if request.form.get("is_current") else 0
        try:
            if make_current:
                db.execute("UPDATE semesters SET is_current = 0")
            db.execute("INSERT INTO semesters (name, start_date, end_date, is_current) VALUES (?, ?, ?, ?)",
                       (name, start.isoformat(), end.isoformat(), make_current))
            db.commit()
            flash(f"{name} added.", "success")
        except sqlite3.IntegrityError:
            db.rollback()
            flash(f"A semester named {name} already exists.", "danger")
    return redirect(url_for("teacher.setup"))


@bp.route("/setup/semester/<int:semester_id>/current", methods=["POST"])
def semester_current(semester_id):
    db = get_db()
    db.execute("UPDATE semesters SET is_current = (id = ?)", (semester_id,))
    db.commit()
    flash("Current semester updated.", "success")
    return redirect(url_for("teacher.setup"))


@bp.route("/setup/semester/<int:semester_id>/delete", methods=["POST"])
def semester_delete(semester_id):
    return _delete_guarded("DELETE FROM semesters WHERE id = ?", (semester_id,), "Semester")


@bp.route("/setup/subject/add", methods=["POST"])
def subject_add():
    code = request.form.get("code", "").strip().upper()
    name = " ".join(request.form.get("name", "").split())
    class_id = request.form.get("class_id", type=int)
    semester_id = request.form.get("semester_id", type=int)
    if not (1 <= len(code) <= 20 and 2 <= len(name) <= 80 and class_id and semester_id):
        flash("Subject code, name, class and semester are required.", "danger")
    else:
        db = get_db()
        try:
            db.execute("INSERT INTO subjects (code, name, class_id, semester_id) VALUES (?, ?, ?, ?)",
                       (code, name, class_id, semester_id))
            db.commit()
            flash(f"Subject {code} - {name} added.", "success")
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Could not add the subject. The code may already exist for that class.", "danger")
    return redirect(url_for("teacher.setup"))


@bp.route("/setup/subject/<int:subject_id>/delete", methods=["POST"])
def subject_delete(subject_id):
    return _delete_guarded("DELETE FROM subjects WHERE id = ?", (subject_id,), "Subject")
