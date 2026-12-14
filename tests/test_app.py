"""
Automated tests for the Smart Attendance Management System.

Run from the project folder with:   python -m unittest discover -s tests -v
Each test gets a fresh temporary database filled with the demo data.
"""
import os
import smtplib
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.db import get_db  # noqa: E402
from app.services import stats  # noqa: E402


class BaseCase(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.remove(self.db_path)
        self.app = create_app({"TESTING": True, "DATABASE": self.db_path, "SECRET_KEY": "test",
                               "SMTP_HOST": "", "SMTP_USER": "", "SMTP_PASSWORD": "",
                               "EMAIL_DEMO_MODE": False})
        self.client = self.app.test_client()

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    # ---- helpers ----
    def post(self, url, data=None, client=None, **kw):
        c = client or self.client
        with c.session_transaction() as s:
            s["_csrf"] = "tok"
        payload = {"csrf_token": "tok"}
        payload.update(data or {})
        return c.post(url, data=payload, **kw)

    def login_teacher(self, client=None):
        r = self.post("/login", {"role": "teacher", "identifier": "teacher@college.edu",
                                 "password": "teacher123"}, client=client)
        self.assertEqual(r.status_code, 302)

    def login_student(self, roll="CSA001", password="student123", client=None):
        return self.post("/login", {"role": "student", "identifier": roll, "password": password}, client=client)

    def q(self, sql, params=()):
        with self.app.app_context():
            return get_db().execute(sql, params).fetchall()

    def ids(self, class_name="CSE-B"):
        """(class_id, subject_id of a current-semester subject, [student ids])"""
        cid = self.q("SELECT id FROM classes WHERE name = ?", (class_name,))[0]["id"]
        sid = self.q("SELECT s.id FROM subjects s JOIN semesters m ON m.id = s.semester_id "
                     "WHERE s.class_id = ? AND m.is_current = 1 ORDER BY s.code", (cid,))[0]["id"]
        students = [r["id"] for r in self.q("SELECT id FROM students WHERE class_id = ? ORDER BY roll_no", (cid,))]
        return cid, sid, students


class AuthTests(BaseCase):
    def test_login_required_and_redirect(self):
        for url in ("/teacher/dashboard", "/student/dashboard", "/teacher/students"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login", r.headers["Location"])
        self.assertEqual(self.client.get("/login").status_code, 200)

    def test_csrf_blocks_post_without_token(self):
        r = self.client.post("/login", data={"role": "teacher", "identifier": "teacher@college.edu",
                                             "password": "teacher123"})
        self.assertEqual(r.status_code, 400)

    def test_wrong_password_and_unknown_user(self):
        r = self.post("/login", {"role": "teacher", "identifier": "teacher@college.edu", "password": "nope"})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Invalid ID or password", r.data)
        r = self.post("/login", {"role": "teacher", "identifier": "ghost@x.com", "password": "nope"})
        self.assertIn(b"Invalid ID or password", r.data)

    def test_passwords_are_hashed(self):
        for row in self.q("SELECT password_hash FROM teachers UNION ALL SELECT password_hash FROM students"):
            self.assertNotIn("123", row["password_hash"])
            self.assertTrue(row["password_hash"].startswith(("scrypt:", "pbkdf2:")))

    def test_roles_are_separated(self):
        self.login_teacher()
        self.assertEqual(self.client.get("/student/dashboard").status_code, 403)
        other = self.app.test_client()
        self.assertEqual(self.login_student(client=other).status_code, 302)
        self.assertEqual(other.get("/teacher/dashboard").status_code, 403)
        self.assertEqual(other.get("/teacher/students").status_code, 403)
        self.assertEqual(other.get("/teacher/reports/export/csv").status_code, 403)

    def test_student_can_login_by_roll_or_email_case_insensitive(self):
        self.assertEqual(self.login_student("csa001").status_code, 302)
        c2 = self.app.test_client()
        self.assertEqual(self.login_student("aarav.patil@student.example.com", client=c2).status_code, 302)

    def test_logout(self):
        self.login_teacher()
        self.assertEqual(self.client.get("/teacher/dashboard").status_code, 200)
        self.assertEqual(self.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/teacher/dashboard").status_code, 302)

    def test_open_redirect_is_blocked(self):
        r = self.post("/login?next=//evil.example.com", {"role": "teacher", "identifier": "teacher@college.edu",
                                                         "password": "teacher123"})
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("evil", r.headers["Location"])

    def test_change_password(self):
        self.login_student()
        r = self.post("/account/password", {"current_password": "wrong", "new_password": "newpass1",
                                            "confirm_password": "newpass1"})
        self.assertIn(b"current password is incorrect", r.data)
        r = self.post("/account/password", {"current_password": "student123", "new_password": "newpass1",
                                            "confirm_password": "newpass1"})
        self.assertEqual(r.status_code, 302)
        self.post("/logout")
        self.assertEqual(self.login_student().status_code, 200)  # old password rejected
        self.assertEqual(self.login_student(password="newpass1").status_code, 302)


class TeacherPageTests(BaseCase):
    def test_all_teacher_pages_render(self):
        self.login_teacher()
        cid, sid, _ = self.ids("CSE-A")
        pages = ["/teacher/dashboard", "/teacher/students", "/teacher/students?q=aarav", "/teacher/students/add",
                 "/teacher/students/1", "/teacher/students/1/edit", "/teacher/attendance/mark",
                 f"/teacher/attendance/mark?class_id={cid}&subject_id={sid}&date={date.today()}&period=1",
                 "/teacher/attendance/records", "/teacher/attendance/records?date=", "/teacher/reports",
                 "/teacher/emails", "/teacher/setup", "/account/password"]
        for url in pages:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)

    def test_dashboard_numbers_are_correct(self):
        self.login_teacher()
        r = self.client.get("/teacher/dashboard")
        total_students = self.q("SELECT COUNT(*) c FROM students")[0]["c"]
        sessions = self.q("SELECT COUNT(*) c FROM (SELECT 1 FROM attendance GROUP BY subject_id, attendance_date, period)")[0]["c"]
        body = r.get_data(as_text=True)
        self.assertIn(f'<div class="stat-value">{total_students}</div>', body)
        self.assertIn(f'<div class="stat-value">{sessions}</div>', body)
        self.assertIn("Recent attendance records", body)

    def test_unknown_pages_give_friendly_404(self):
        self.login_teacher()
        for url in ("/teacher/students/9999", "/teacher/students/9999/edit", "/nope"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 404)
            self.assertIn(b"Page not found", r.data)


class StudentCrudTests(BaseCase):
    def form(self, **over):
        cid = self.ids("CSE-A")[0]
        data = {"name": "Test Student", "roll_no": "CSA777", "class_id": str(cid), "email": "test.student@example.com",
                "parent_email": "parent.test@example.com", "password": "secret12"}
        data.update(over)
        return data

    def test_add_edit_search_delete(self):
        self.login_teacher()
        r = self.post("/teacher/students/add", self.form())
        self.assertEqual(r.status_code, 302)
        row = self.q("SELECT * FROM students WHERE roll_no = 'CSA777'")[0]
        self.assertNotEqual(row["password_hash"], "secret12")

        # search by roll number and by name
        self.assertIn(b"Test Student", self.client.get("/teacher/students?q=CSA777").data)
        self.assertIn(b"Test Student", self.client.get("/teacher/students?q=test stud").data)
        self.assertNotIn(b"Aarav Patil", self.client.get("/teacher/students?q=CSA777").data)

        # edit (password left blank keeps the old hash)
        r = self.post(f"/teacher/students/{row['id']}/edit",
                      self.form(name="Renamed Student", parent_email="new.parent@example.com", password=""))
        self.assertEqual(r.status_code, 302)
        row2 = self.q("SELECT * FROM students WHERE id = ?", (row["id"],))[0]
        self.assertEqual(row2["name"], "Renamed Student")
        self.assertEqual(row2["parent_email"], "new.parent@example.com")
        self.assertEqual(row2["password_hash"], row["password_hash"])
        # the new student can log in
        c2 = self.app.test_client()
        self.assertEqual(self.login_student("CSA777", "secret12", client=c2).status_code, 302)

        # delete
        r = self.post(f"/teacher/students/{row['id']}/delete")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.q("SELECT COUNT(*) c FROM students WHERE roll_no = 'CSA777'")[0]["c"], 0)

    def test_validation_errors(self):
        self.login_teacher()
        before = self.q("SELECT COUNT(*) c FROM students")[0]["c"]
        cases = [(self.form(roll_no="CSA001"), b"already registered"),
                 (self.form(email="not-an-email"), b"valid student email"),
                 (self.form(parent_email="bad@"), b"valid parent email"),
                 (self.form(name="A"), b"Name must be"),
                 (self.form(password="123"), b"at least 6 characters"),
                 (self.form(class_id="9999"), b"valid class"),
                 (self.form(email="aarav.patil@student.example.com"), b"already used")]
        for data, message in cases:
            r = self.post("/teacher/students/add", data)
            self.assertEqual(r.status_code, 200)
            self.assertIn(message, r.data)
        self.assertEqual(self.q("SELECT COUNT(*) c FROM students")[0]["c"], before)

    def test_delete_student_removes_their_attendance(self):
        self.login_teacher()
        sid = self.q("SELECT id FROM students WHERE roll_no = 'CSA001'")[0]["id"]
        self.assertGreater(self.q("SELECT COUNT(*) c FROM attendance WHERE student_id = ?", (sid,))[0]["c"], 0)
        self.post(f"/teacher/students/{sid}/delete")
        self.assertEqual(self.q("SELECT COUNT(*) c FROM attendance WHERE student_id = ?", (sid,))[0]["c"], 0)

    def test_csv_export_neutralises_formulas(self):
        self.login_teacher()
        self.post("/teacher/students/add", self.form(name="=HYPERLINK(1)", roll_no="CSA778", email="x1@example.com"))
        sid = self.q("SELECT id FROM students WHERE roll_no = 'CSA778'")[0]["id"]
        r = self.client.get(f"/teacher/students/{sid}/export/csv")
        # the student name is in the preamble row, written as text, not a formula
        self.assertIn("'=HYPERLINK(1)", r.get_data(as_text=True))


class AttendanceTests(BaseCase):
    OLD = "2020-01-06"  # a date with no seeded data

    def payload(self, class_id, subject_id, students, absent=(), day=None, period=1):
        data = {"class_id": str(class_id), "subject_id": str(subject_id), "date": day or self.OLD,
                "period": str(period)}
        for s in students:
            data[f"status_{s}"] = "Absent" if s in absent else "Present"
        return data

    def test_mark_save_edit_without_duplicates(self):
        self.login_teacher()
        cid, sid, students = self.ids("CSE-B")
        r = self.post("/teacher/attendance/mark", self.payload(cid, sid, students, absent=students[:2]))
        self.assertEqual(r.status_code, 302)
        rows = self.q("SELECT status FROM attendance WHERE subject_id = ? AND attendance_date = ?", (sid, self.OLD))
        self.assertEqual(len(rows), len(students))
        self.assertEqual(sum(r["status"] == "Absent" for r in rows), 2)

        # saving the same session again must UPDATE, never duplicate
        r = self.post("/teacher/attendance/mark", self.payload(cid, sid, students, absent=students[2:3]),
                      follow_redirects=True)
        self.assertIn(b"updated", r.data)
        self.assertIn(b"Editing saved attendance", r.data)
        rows = self.q("SELECT status FROM attendance WHERE subject_id = ? AND attendance_date = ?", (sid, self.OLD))
        self.assertEqual(len(rows), len(students))
        self.assertEqual(sum(r["status"] == "Absent" for r in rows), 1)

        # a different period on the same day is a separate class session
        self.post("/teacher/attendance/mark", self.payload(cid, sid, students, period=2))
        self.assertEqual(self.q("SELECT COUNT(*) c FROM attendance WHERE subject_id = ? AND attendance_date = ?",
                                (sid, self.OLD))[0]["c"], len(students) * 2)

    def test_database_rejects_duplicates(self):
        import sqlite3
        cid, sid, students = self.ids("CSE-B")
        with self.app.app_context():
            db = get_db()
            db.execute("INSERT INTO attendance (student_id, class_id, subject_id, attendance_date, period, status) "
                       "VALUES (?, ?, ?, '2020-02-03', 1, 'Present')", (students[0], cid, sid))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO attendance (student_id, class_id, subject_id, attendance_date, period, status) "
                           "VALUES (?, ?, ?, '2020-02-03', 1, 'Absent')", (students[0], cid, sid))

    def test_validation(self):
        self.login_teacher()
        cid, sid, students = self.ids("CSE-B")
        count = lambda: self.q("SELECT COUNT(*) c FROM attendance")[0]["c"]
        before = count()
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.post("/teacher/attendance/mark", self.payload(cid, sid, students, day=tomorrow))        # future
        self.post("/teacher/attendance/mark", self.payload(cid, sid, students, day="garbage"))       # bad date
        self.post("/teacher/attendance/mark", self.payload(cid, sid, students, period=11))           # bad period
        other_class = self.ids("CSE-A")[0]
        self.post("/teacher/attendance/mark", self.payload(other_class, sid, students))              # subject/class mismatch
        incomplete = self.payload(cid, sid, students)
        del incomplete[f"status_{students[0]}"]
        r = self.post("/teacher/attendance/mark", incomplete, follow_redirects=True)                  # missing a student
        self.assertIn(b"Please mark", r.data)
        invalid = self.payload(cid, sid, students)
        invalid[f"status_{students[0]}"] = "Maybe"
        self.post("/teacher/attendance/mark", invalid)                                               # bad value
        self.assertEqual(count(), before)

    def test_percentage_formula_35_of_40_is_87_5(self):
        """The example from the project brief: 40 classes, 35 attended = 87.5%."""
        self.login_teacher()
        cid, sid, students = self.ids("CSE-B")
        # use a brand-new subject so no seeded data interferes
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        self.post("/teacher/setup/subject/add", {"code": "TST1", "name": "Test Subject", "class_id": str(cid),
                                                 "semester_id": str(sem)})
        new_sid = self.q("SELECT id FROM subjects WHERE code = 'TST1'")[0]["id"]
        target = students[0]
        start = date(2021, 3, 1)
        for i in range(40):
            day = (start + timedelta(days=i)).isoformat()
            absent = [target] if i < 5 else []   # absent for 5 classes -> present for 35
            self.post("/teacher/attendance/mark", self.payload(cid, new_sid, students, absent=absent, day=day))
        with self.app.app_context():
            rows = stats.student_subject_stats(get_db(), target, sem)
            row = next(r for r in rows if r["subject_id"] == new_sid)
        self.assertEqual((row["total"], row["present"], row["absent"]), (40, 35, 5))
        self.assertEqual(row["percentage"], 87.5)
        self.assertEqual(stats.percentage(0, 0), 0.0)
        self.assertEqual(stats.percentage(2, 3), 66.67)

    def test_records_filter_edit_export_and_delete_session(self):
        self.login_teacher()
        cid, sid, students = self.ids("CSE-B")
        self.post("/teacher/attendance/mark", self.payload(cid, sid, students, absent=students[:1]))
        r = self.client.get(f"/teacher/attendance/records?date={self.OLD}&class_id={cid}")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"1 session on 06 Jan 2020", r.data)
        for fmt, mime in (("csv", "text/csv"), ("pdf", "application/pdf")):
            r = self.client.get(f"/teacher/attendance/records/export/{fmt}?date={self.OLD}")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.mimetype.startswith(mime))
        r = self.client.get(f"/teacher/attendance/records/export/csv?date={self.OLD}")
        self.assertEqual(r.get_data(as_text=True).count("\n"), len(students) + 1)  # header + one row per student

        r = self.post("/teacher/attendance/delete-session", {"subject_id": str(sid), "date": self.OLD, "period": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.q("SELECT COUNT(*) c FROM attendance WHERE attendance_date = ?", (self.OLD,))[0]["c"], 0)


class ReportAndEmailTests(BaseCase):
    def test_semester_report_matches_raw_sql(self):
        self.login_teacher()
        cid, sid, students = self.ids("CSE-A")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        with self.app.app_context():
            report = stats.class_report(get_db(), cid, sem)
        for st in report["students"]:
            raw = self.q("SELECT COUNT(*) t, SUM(a.status = 'Present') p FROM attendance a JOIN subjects s ON s.id = a.subject_id "
                         "WHERE a.student_id = ? AND s.semester_id = ?", (st["id"], sem))[0]
            self.assertEqual((st["total"], st["present"]), (raw["t"], raw["p"]))
            self.assertEqual(st["percentage"], round(raw["p"] * 100 / raw["t"], 2))
        r = self.client.get(f"/teacher/reports?class_id={cid}&semester_id={sem}")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Aarav Patil", r.data)
        # exports
        r = self.client.get(f"/teacher/reports/export/csv?class_id={cid}&semester_id={sem}")
        self.assertIn("Overall %", r.get_data(as_text=True))
        self.assertTrue(r.get_data(as_text=True).startswith("﻿"))
        r = self.client.get(f"/teacher/reports/export/pdf?class_id={cid}&semester_id={sem}")
        self.assertTrue(r.data.startswith(b"%PDF"))

    def test_demo_mode_generates_but_does_not_send(self):
        self.login_teacher()
        cid, _, students = self.ids("CSE-B")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        with mock.patch("smtplib.SMTP") as smtp, mock.patch("smtplib.SMTP_SSL") as smtp_ssl:
            r = self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem)}, follow_redirects=True)
            smtp.assert_not_called()
            smtp_ssl.assert_not_called()
        self.assertIn(b"DEMO MODE", r.data)
        logs = self.q("SELECT * FROM email_logs")
        self.assertEqual(len(logs), len(students) * 2)               # student + parent each
        self.assertTrue(all(l["status"] == "demo" for l in logs))
        self.assertEqual({l["recipient_type"] for l in logs}, {"student", "parent"})

        # the email contains every required field
        mail = next(l for l in logs if l["recipient_type"] == "parent")
        st = self.q("SELECT * FROM students WHERE id = ?", (mail["student_id"],))[0]
        text = mail["body_text"]
        for needle in (st["name"], st["roll_no"], "Semester 5", "Total classes conducted", "Total classes attended",
                       "Total absences", "Overall attendance", "Subject-wise attendance", "Parent/Guardian"):
            self.assertIn(needle, text)
        for code in ("CS501", "CS502", "CS503", "CS504", "CS505"):
            self.assertIn(code, text)
        r = self.client.get(f"/teacher/emails/{mail['id']}")
        self.assertEqual(r.status_code, 200)
        self.assertIn(st["name"].encode(), r.data)
        self.assertIn(b"sandbox", r.data)
        self.assertEqual(self.client.get("/teacher/emails").status_code, 200)

    def test_single_student_send(self):
        self.login_teacher()
        cid, _, students = self.ids("CSE-B")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem), "student_id": str(students[0])})
        self.assertEqual(self.q("SELECT COUNT(*) c FROM email_logs")[0]["c"], 2)

    def test_email_numbers_match_dashboard_numbers(self):
        self.login_teacher()
        cid, _, students = self.ids("CSE-B")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem), "student_id": str(students[0])})
        mail = self.q("SELECT body_text FROM email_logs WHERE recipient_type = 'student'")[0]
        raw = self.q("SELECT COUNT(*) t, SUM(a.status = 'Present') p FROM attendance a JOIN subjects s ON s.id = a.subject_id "
                     "WHERE a.student_id = ? AND s.semester_id = ?", (students[0], sem))[0]
        self.assertIn(f"Total classes conducted : {raw['t']}", mail["body_text"])
        self.assertIn(f"Total classes attended  : {raw['p']}", mail["body_text"])
        self.assertIn(f"Total absences          : {raw['t'] - raw['p']}", mail["body_text"])

    def test_email_html_escapes_student_names(self):
        self.login_teacher()
        cid = self.ids("CSE-A")[0]
        self.post("/teacher/students/add", {"name": "<script>alert(1)</script>", "roll_no": "XSS1", "class_id": str(cid),
                                            "email": "xss@example.com", "parent_email": "xsp@example.com", "password": "secret12"})
        sid = self.q("SELECT id FROM students WHERE roll_no = 'XSS1'")[0]["id"]
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem), "student_id": str(sid)})
        mail = self.q("SELECT * FROM email_logs LIMIT 1")[0]
        self.assertNotIn("<script>", mail["body_html"])
        page = self.client.get(f"/teacher/emails/{mail['id']}").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        listing = self.client.get("/teacher/students").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", listing)

    def test_live_smtp_sends_to_student_and_parent(self):
        self.login_teacher()
        self.app.config.update(SMTP_HOST="smtp.test", SMTP_PORT=587, SMTP_USER="sender@test.com",
                               SMTP_PASSWORD="SuperSecretPw", SMTP_USE_TLS=True)
        sent = []

        class FakeSMTP:
            def __init__(self, host, port, timeout=None): self.host, self.port = host, port
            def starttls(self, context=None): sent.append("tls")
            def login(self, user, pw): sent.append(("login", user, pw))
            def send_message(self, msg): sent.append(msg)
            def quit(self): sent.append("quit")

        cid, _, students = self.ids("CSE-B")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        with mock.patch("smtplib.SMTP", FakeSMTP):
            self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem), "student_id": str(students[0])})
        messages = [m for m in sent if hasattr(m, "get_content_type")]
        self.assertEqual(len(messages), 2)
        st = self.q("SELECT * FROM students WHERE id = ?", (students[0],))[0]
        self.assertEqual({m["To"] for m in messages}, {st["email"], st["parent_email"]})
        self.assertIn("tls", sent)
        self.assertEqual(messages[0].get_content_type(), "multipart/alternative")
        self.assertTrue(all(l["status"] == "sent" for l in self.q("SELECT status FROM email_logs")))

    def test_smtp_failure_is_logged_without_leaking_password(self):
        self.login_teacher()
        self.app.config.update(SMTP_HOST="smtp.test", SMTP_USER="sender@test.com", SMTP_PASSWORD="SuperSecretPw")

        class BadSMTP:
            def __init__(self, *a, **k): pass
            def starttls(self, context=None): pass
            def login(self, u, p): raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
            def quit(self): pass

        cid, _, students = self.ids("CSE-B")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        with mock.patch("smtplib.SMTP", BadSMTP):
            r = self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem),
                                                    "student_id": str(students[0])}, follow_redirects=True)
        self.assertIn(b"failed", r.data)
        logs = self.q("SELECT * FROM email_logs")
        self.assertTrue(logs and all(l["status"] == "failed" for l in logs))
        self.assertTrue(all("SuperSecretPw" not in (l["error"] or "") for l in logs))

    def test_force_demo_mode_even_with_smtp_configured(self):
        self.login_teacher()
        self.app.config.update(SMTP_HOST="smtp.test", SMTP_USER="u", SMTP_PASSWORD="p", EMAIL_DEMO_MODE=True)
        cid, _, students = self.ids("CSE-B")
        sem = self.q("SELECT id FROM semesters WHERE is_current = 1")[0]["id"]
        with mock.patch("smtplib.SMTP") as smtp:
            self.post("/teacher/reports/send", {"class_id": str(cid), "semester_id": str(sem), "student_id": str(students[0])})
            smtp.assert_not_called()
        self.assertTrue(all(l["status"] == "demo" for l in self.q("SELECT status FROM email_logs")))


class StudentSideTests(BaseCase):
    def test_all_student_pages_render_and_show_own_data(self):
        self.login_student("CSA005")  # Vihaan Shah (seeded well below 75%)
        for url in ("/student/dashboard", "/student/dashboard?semester=all", "/student/profile", "/student/subjects",
                    "/student/subjects?semester=all", "/student/attendance", "/student/attendance?status=Absent",
                    "/student/semesters"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
        body = self.client.get("/student/dashboard").get_data(as_text=True)
        self.assertIn("Vihaan", body)
        self.assertNotIn("Aarav Patil", body)
        sid = self.q("SELECT id FROM students WHERE roll_no = 'CSA005'")[0]["id"]
        raw = self.q("SELECT COUNT(*) t, SUM(a.status='Present') p FROM attendance a JOIN subjects s ON s.id=a.subject_id "
                     "JOIN semesters m ON m.id = s.semester_id WHERE a.student_id = ? AND m.is_current = 1", (sid,))[0]
        self.assertIn(f'<div class="stat-value">{raw["t"]}</div>', body)
        self.assertIn(f'<div class="stat-value">{raw["p"]}</div>', body)
        self.assertIn("Low attendance", body)   # CSA003 is seeded below 75%

    def test_history_filters_and_exports(self):
        self.login_student("CSA001")
        sid = self.q("SELECT id FROM students WHERE roll_no = 'CSA001'")[0]["id"]
        absent = self.q("SELECT COUNT(*) c FROM attendance WHERE student_id = ? AND status = 'Absent'", (sid,))[0]["c"]
        r = self.client.get("/student/attendance?status=Absent")
        self.assertIn(f"{absent} record".encode(), r.data)
        for fmt, mime in (("csv", "text/csv"), ("pdf", "application/pdf")):
            r = self.client.get(f"/student/attendance/export/{fmt}?status=Absent")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.mimetype.startswith(mime))
        csv_text = self.client.get("/student/attendance/export/csv").get_data(as_text=True)
        total = self.q("SELECT COUNT(*) c FROM attendance WHERE student_id = ?", (sid,))[0]["c"]
        self.assertEqual(len([l for l in csv_text.splitlines() if l.strip()]), total + 3)  # 2 preamble + header

    def test_semester_reports_and_isolation(self):
        self.login_student("CSA001")
        sems = self.q("SELECT id FROM semesters")
        for s in sems:
            for fmt in ("csv", "pdf"):
                self.assertEqual(self.client.get(f"/student/semesters/{s['id']}/export/{fmt}").status_code, 200)
        self.assertEqual(self.client.get("/student/semesters/9999/export/pdf").status_code, 404)
        # the CSV only contains this student
        text = self.client.get(f"/student/semesters/{sems[0]['id']}/export/csv").get_data(as_text=True)
        self.assertIn("CSA001", text)
        self.assertNotIn("CSA002", text)


class SetupTests(BaseCase):
    def test_setup_add_and_guarded_delete(self):
        self.login_teacher()
        cid, sid, _ = self.ids("CSE-A")   # look these up BEFORE the current semester changes
        self.post("/teacher/setup/class/add", {"name": "ECE-A", "department": "Electronics"})
        self.assertEqual(self.q("SELECT COUNT(*) c FROM classes WHERE name = 'ECE-A'")[0]["c"], 1)
        r = self.post("/teacher/setup/class/add", {"name": "ECE-A"}, follow_redirects=True)
        self.assertIn(b"already exists", r.data)

        self.post("/teacher/setup/semester/add", {"name": "Semester 6", "start_date": "2027-01-05", "end_date": "2027-05-30",
                                                  "is_current": "on"})
        current = self.q("SELECT name FROM semesters WHERE is_current = 1")
        self.assertEqual([c["name"] for c in current], ["Semester 6"])
        r = self.post("/teacher/setup/semester/add", {"name": "Bad", "start_date": "2027-05-30", "end_date": "2027-01-05"},
                      follow_redirects=True)
        self.assertIn(b"cannot be before", r.data)

        # classes/semesters/subjects that are still in use cannot be deleted
        r = self.post(f"/teacher/setup/class/{cid}/delete", follow_redirects=True)
        self.assertIn(b"Cannot delete", r.data)
        self.assertEqual(self.q("SELECT COUNT(*) c FROM classes WHERE id = ?", (cid,))[0]["c"], 1)
        r = self.post(f"/teacher/setup/subject/{sid}/delete", follow_redirects=True)
        self.assertIn(b"Cannot delete", r.data)

        # an empty class can be deleted
        ece = self.q("SELECT id FROM classes WHERE name = 'ECE-A'")[0]["id"]
        self.post(f"/teacher/setup/class/{ece}/delete")
        self.assertEqual(self.q("SELECT COUNT(*) c FROM classes WHERE id = ?", (ece,))[0]["c"], 0)

    def test_set_current_semester(self):
        self.login_teacher()
        old = self.q("SELECT id FROM semesters WHERE is_current = 0")[0]["id"]
        self.post(f"/teacher/setup/semester/{old}/current")
        self.assertEqual([r["id"] for r in self.q("SELECT id FROM semesters WHERE is_current = 1")], [old])


class AdviceTests(unittest.TestCase):
    def test_advice_math(self):
        # 30/40 = 75% -> exactly at the minimum, cannot miss any
        self.assertEqual(stats.advice(30, 40, 75), {"kind": "safe", "count": 0})
        # 36/40 = 90% -> can miss 8 more (36/48 = 75%)
        self.assertEqual(stats.advice(36, 40, 75), {"kind": "safe", "count": 8})
        # 20/40 = 50% -> needs 40 more (60/80 = 75%)
        self.assertEqual(stats.advice(20, 40, 75), {"kind": "need", "count": 40})
        self.assertIsNone(stats.advice(0, 0, 75))


if __name__ == "__main__":
    unittest.main()
