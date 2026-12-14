"""
All attendance calculations live here, so dashboards, reports, exports and
emails always show the same numbers.

    Attendance % = (classes present / classes conducted) x 100

"Classes conducted" for a student = number of attendance rows saved for that
student (each row is one class session, marked Present or Absent).
"""
import math
from datetime import datetime

from flask import current_app


def percentage(present, total):
    """87.5 for 35 of 40. Returns 0 when no classes were held yet."""
    return round(present * 100.0 / total, 2) if total else 0.0


def summarize(subject_rows):
    """Add up a list of subject rows -> overall totals + percentage."""
    total = sum(r["total"] for r in subject_rows)
    present = sum(r["present"] for r in subject_rows)
    return {"total": total, "present": present, "absent": total - present,
            "percentage": percentage(present, total)}


def advice(present, total, threshold):
    """How many classes must be attended to reach the minimum, or can be missed safely."""
    if total == 0 or threshold >= 100:
        return None
    if present * 100 >= threshold * total:
        return {"kind": "safe", "count": max(0, math.floor(100 * present / threshold - total + 1e-9))}
    need = math.ceil((threshold * total - 100 * present) / (100 - threshold) - 1e-9)
    return {"kind": "need", "count": need}


# ------------------------------------------------------------ one student ---
def student_subject_stats(db, student_id, semester_id=None):
    """Subject-wise attendance for one student (optionally one semester only)."""
    threshold = current_app.config["ATTENDANCE_THRESHOLD"]
    rows = db.execute(
        """
        SELECT sub.id AS subject_id, sub.code, sub.name,
               sem.id AS semester_id, sem.name AS semester_name, sem.start_date,
               sem.end_date, sem.is_current,
               COUNT(a.id) AS total,
               COALESCE(SUM(a.status = 'Present'), 0) AS present
        FROM subjects sub
        JOIN semesters sem ON sem.id = sub.semester_id
        JOIN students st   ON st.id = :sid
        LEFT JOIN attendance a ON a.subject_id = sub.id AND a.student_id = st.id
        WHERE (sub.class_id = st.class_id OR a.id IS NOT NULL)
          AND (:sem IS NULL OR sub.semester_id = :sem)
        GROUP BY sub.id
        ORDER BY sem.start_date DESC, sub.name
        """,
        {"sid": student_id, "sem": semester_id},
    ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["absent"] = item["total"] - item["present"]
        item["percentage"] = percentage(item["present"], item["total"])
        item["advice"] = advice(item["present"], item["total"], threshold)
        result.append(item)
    return result


def student_semesters(db, student_id):
    """Semester-wise report: [{semester info, subjects, summary}, ...] newest first."""
    groups = {}
    for s in student_subject_stats(db, student_id):
        group = groups.setdefault(s["semester_id"], {
            "id": s["semester_id"], "name": s["semester_name"], "start_date": s["start_date"],
            "end_date": s["end_date"], "is_current": s["is_current"], "subjects": []})
        group["subjects"].append(s)
    out = list(groups.values())
    for g in out:
        g["summary"] = summarize(g["subjects"])
    return out


def student_history(db, student_id, semester_id=None, subject_id=None, status=None,
                    date_from=None, date_to=None, limit=None):
    """Day-by-day attendance rows for one student (newest first)."""
    sql = """
        SELECT a.attendance_date, a.period, a.status, sub.code AS subject_code,
               sub.name AS subject_name, sem.name AS semester_name
        FROM attendance a
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN semesters sem ON sem.id = sub.semester_id
        WHERE a.student_id = ?
    """
    params = [student_id]
    if semester_id:
        sql += " AND sub.semester_id = ?"
        params.append(semester_id)
    if subject_id:
        sql += " AND a.subject_id = ?"
        params.append(subject_id)
    if status in ("Present", "Absent"):
        sql += " AND a.status = ?"
        params.append(status)
    if date_from:
        sql += " AND a.attendance_date >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND a.attendance_date <= ?"
        params.append(date_to)
    sql += " ORDER BY a.attendance_date DESC, a.period DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return db.execute(sql, params).fetchall()


def student_monthly_trend(db, student_id, semester_id=None):
    """Attendance % per month, for the line chart."""
    rows = db.execute(
        """
        SELECT strftime('%Y-%m', a.attendance_date) AS month,
               COUNT(*) AS total, SUM(a.status = 'Present') AS present
        FROM attendance a JOIN subjects sub ON sub.id = a.subject_id
        WHERE a.student_id = :sid AND (:sem IS NULL OR sub.semester_id = :sem)
        GROUP BY month ORDER BY month
        """,
        {"sid": student_id, "sem": semester_id},
    ).fetchall()
    return {
        "labels": [datetime.strptime(r["month"], "%Y-%m").strftime("%b %Y") for r in rows],
        "values": [percentage(r["present"], r["total"]) for r in rows],
    }


def current_semester_id(db):
    row = db.execute("SELECT id FROM semesters WHERE is_current = 1 ORDER BY start_date DESC").fetchone()
    return row["id"] if row else None


# ------------------------------------------------------- class-wide report --
def class_report(db, class_id, semester_id):
    """Every student of a class with subject-wise and overall attendance for a semester."""
    subjects = [dict(r) for r in db.execute(
        "SELECT id, code, name FROM subjects WHERE class_id = ? AND semester_id = ? ORDER BY name",
        (class_id, semester_id)).fetchall()]

    students = {}
    for st in db.execute(
        "SELECT id, name, roll_no, email, parent_email FROM students WHERE class_id = ? ORDER BY roll_no",
        (class_id,)
    ).fetchall():
        item = dict(st)
        item["subjects"] = {}
        students[st["id"]] = item

    rows = db.execute(
        """
        SELECT a.student_id, a.subject_id, COUNT(*) AS total,
               SUM(a.status = 'Present') AS present
        FROM attendance a JOIN subjects sub ON sub.id = a.subject_id
        WHERE sub.class_id = ? AND sub.semester_id = ?
        GROUP BY a.student_id, a.subject_id
        """,
        (class_id, semester_id),
    ).fetchall()
    for r in rows:
        if r["student_id"] in students:
            students[r["student_id"]]["subjects"][r["subject_id"]] = {
                "total": r["total"], "present": r["present"],
                "absent": r["total"] - r["present"],
                "percentage": percentage(r["present"], r["total"]),
            }

    threshold = current_app.config["ATTENDANCE_THRESHOLD"]
    for st in students.values():
        for sub in subjects:  # make sure every subject has an entry
            st["subjects"].setdefault(sub["id"], {"total": 0, "present": 0, "absent": 0, "percentage": 0.0})
        totals = summarize(list(st["subjects"].values()))
        st.update(totals)
        st["low"] = totals["total"] > 0 and totals["percentage"] < threshold
    return {"subjects": subjects, "students": list(students.values())}


# --------------------------------------------------------- teacher home -----
def teacher_dashboard(db, today_iso):
    """Everything shown on the teacher dashboard."""
    threshold = current_app.config["ATTENDANCE_THRESHOLD"]

    def one(sql, params=()):
        return db.execute(sql, params).fetchone()

    total_students = one("SELECT COUNT(*) FROM students")[0]
    total_classes = one("SELECT COUNT(*) FROM classes")[0]
    sessions = one("SELECT COUNT(*) FROM (SELECT 1 FROM attendance GROUP BY subject_id, attendance_date, period)")[0]

    t = one("SELECT COUNT(*) AS total, COALESCE(SUM(status='Present'),0) AS present FROM attendance "
            "WHERE attendance_date = ?", (today_iso,))
    today_sessions = one(
        "SELECT COUNT(*) FROM (SELECT 1 FROM attendance WHERE attendance_date = ? "
        "GROUP BY subject_id, period)", (today_iso,))[0]
    today = {"sessions": today_sessions, "total": t["total"], "present": t["present"],
             "absent": t["total"] - t["present"], "percentage": percentage(t["present"], t["total"])}

    o = one("SELECT COUNT(*) AS total, COALESCE(SUM(status='Present'),0) AS present FROM attendance")
    overall = {"total": o["total"], "present": o["present"], "absent": o["total"] - o["present"],
               "percentage": percentage(o["present"], o["total"])}

    recent = db.execute(
        """
        SELECT a.attendance_date, a.period, a.subject_id, a.class_id,
               sub.code AS subject_code, sub.name AS subject_name, c.name AS class_name,
               COUNT(*) AS total, SUM(a.status = 'Present') AS present
        FROM attendance a
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN classes c ON c.id = a.class_id
        GROUP BY a.subject_id, a.attendance_date, a.period
        ORDER BY a.attendance_date DESC, a.period DESC LIMIT 8
        """
    ).fetchall()

    subj = db.execute(
        """
        SELECT sub.code, sub.name, c.name AS class_name, COUNT(*) AS total,
               SUM(a.status = 'Present') AS present
        FROM attendance a
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN semesters sem ON sem.id = sub.semester_id
        JOIN classes c ON c.id = sub.class_id
        WHERE sem.is_current = 1
        GROUP BY sub.id ORDER BY c.name, sub.code
        """
    ).fetchall()
    subject_chart = {
        "labels": [f"{r['code']} ({r['class_name']})" for r in subj],
        "full": [f"{r['name']} - {r['class_name']}" for r in subj],
        "values": [percentage(r["present"], r["total"]) for r in subj],
    }

    days = db.execute(
        "SELECT attendance_date, COUNT(*) AS total, SUM(status='Present') AS present FROM attendance "
        "GROUP BY attendance_date ORDER BY attendance_date DESC LIMIT 10"
    ).fetchall()[::-1]
    trend = {
        "labels": [datetime.strptime(d["attendance_date"], "%Y-%m-%d").strftime("%d %b") for d in days],
        "values": [percentage(d["present"], d["total"]) for d in days],
    }

    low = [dict(r, percentage=percentage(r["present"], r["total"])) for r in db.execute(
        """
        SELECT st.id, st.name, st.roll_no, c.name AS class_name, COUNT(a.id) AS total,
               SUM(a.status = 'Present') AS present
        FROM students st
        JOIN classes c ON c.id = st.class_id
        JOIN attendance a ON a.student_id = st.id
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN semesters sem ON sem.id = sub.semester_id AND sem.is_current = 1
        GROUP BY st.id
        """
    ).fetchall()]
    low = sorted([s for s in low if s["percentage"] < threshold], key=lambda s: s["percentage"])

    return {"total_students": total_students, "total_classes": total_classes, "sessions": sessions,
            "today": today, "overall": overall, "recent": recent, "subject_chart": subject_chart,
            "trend": trend, "low_students": low[:6], "low_count": len(low)}
