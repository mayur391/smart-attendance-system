"""
Semester report emails.

* Credentials come from environment variables / .env (see config.py).
* If SMTP is not configured (or EMAIL_DEMO_MODE=true) the emails are only
  GENERATED and saved in the Email Log, so the feature can be demonstrated
  without sending anything.
"""
import smtplib
import ssl
from email.message import EmailMessage
from html import escape

from flask import current_app

from .stats import student_subject_stats, summarize


def smtp_configured(cfg):
    return bool(cfg.get("SMTP_HOST") and cfg.get("SMTP_USER") and cfg.get("SMTP_PASSWORD"))


def is_demo_mode(cfg):
    return cfg.get("EMAIL_DEMO_MODE") or not smtp_configured(cfg)


def _pct(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") + "%"


def build_report(student, class_name, semester, subjects, summary, recipient_type, sender_name):
    """Return (email_subject, plain_text_body, html_body)."""
    cfg = current_app.config
    threshold = cfg["ATTENDANCE_THRESHOLD"]
    college = cfg["COLLEGE_NAME"]
    low = summary["total"] > 0 and summary["percentage"] < threshold

    greeting = (f"Dear Parent/Guardian of {student['name']}," if recipient_type == "parent"
                else f"Dear {student['name']},")
    subject = f"Attendance Report - {semester['name']} - {student['name']} ({student['roll_no']})"
    warning = (f"NOTICE: Overall attendance is below the required minimum of {_pct(threshold)}."
               if low else "")

    # ---------------- plain text ----------------
    lines = [greeting, "",
             f"Please find the attendance report for {semester['name']}.", "",
             f"Student Name   : {student['name']}",
             f"Roll Number    : {student['roll_no']}",
             f"Class          : {class_name}",
             f"Semester       : {semester['name']}", "",
             f"Total classes conducted : {summary['total']}",
             f"Total classes attended  : {summary['present']}",
             f"Total absences          : {summary['absent']}",
             f"Overall attendance      : {_pct(summary['percentage'])}", "",
             "Subject-wise attendance:"]
    for s in subjects:
        value = _pct(s["percentage"]) if s["total"] else "no classes yet"
        lines.append(f"  - {s['name']} ({s['code']}): {s['present']}/{s['total']} classes - {value}")
    if warning:
        lines += ["", warning]
    lines += ["", "Regards,", sender_name, college]
    text = "\n".join(lines)

    # ---------------- HTML (every value is escaped) ----------------
    e = escape
    rows = "".join(
        f"<tr><td style='padding:6px 10px;border:1px solid #e2e8f0'>{e(s['name'])} ({e(s['code'])})</td>"
        f"<td style='padding:6px 10px;border:1px solid #e2e8f0;text-align:center'>{s['present']}/{s['total']}</td>"
        f"<td style='padding:6px 10px;border:1px solid #e2e8f0;text-align:center'>"
        f"{_pct(s['percentage']) if s['total'] else '-'}</td></tr>" for s in subjects)
    color = "#b91c1c" if low else "#0f766e"
    html = f"""<div style="font-family:Arial,Helvetica,sans-serif;max-width:620px;color:#0f172a">
<div style="background:#0f766e;color:#fff;padding:14px 18px;border-radius:8px 8px 0 0">
<strong>{e(college)}</strong><br><span style="font-size:13px">Semester Attendance Report</span></div>
<div style="border:1px solid #e2e8f0;border-top:0;padding:18px;border-radius:0 0 8px 8px">
<p>{e(greeting)}</p>
<p>Please find the attendance report for <strong>{e(semester['name'])}</strong>.</p>
<table style="border-collapse:collapse;font-size:14px;margin-bottom:12px">
<tr><td style="padding:3px 14px 3px 0;color:#64748b">Student Name</td><td><strong>{e(student['name'])}</strong></td></tr>
<tr><td style="padding:3px 14px 3px 0;color:#64748b">Roll Number</td><td>{e(student['roll_no'])}</td></tr>
<tr><td style="padding:3px 14px 3px 0;color:#64748b">Class</td><td>{e(class_name)}</td></tr>
<tr><td style="padding:3px 14px 3px 0;color:#64748b">Semester</td><td>{e(semester['name'])}</td></tr></table>
<table style="border-collapse:collapse;font-size:14px;margin-bottom:14px">
<tr><td style="padding:3px 14px 3px 0">Total classes conducted</td><td><strong>{summary['total']}</strong></td></tr>
<tr><td style="padding:3px 14px 3px 0">Total classes attended</td><td><strong>{summary['present']}</strong></td></tr>
<tr><td style="padding:3px 14px 3px 0">Total absences</td><td><strong>{summary['absent']}</strong></td></tr>
<tr><td style="padding:3px 14px 3px 0">Overall attendance</td>
<td><strong style="color:{color};font-size:18px">{_pct(summary['percentage'])}</strong></td></tr></table>
<table style="border-collapse:collapse;font-size:14px;width:100%">
<tr style="background:#f1f5f9"><th style="padding:6px 10px;border:1px solid #e2e8f0;text-align:left">Subject</th>
<th style="padding:6px 10px;border:1px solid #e2e8f0">Attended / Conducted</th>
<th style="padding:6px 10px;border:1px solid #e2e8f0">Attendance %</th></tr>{rows}</table>
{f'<p style="color:#b91c1c"><strong>{e(warning)}</strong></p>' if warning else ''}
<p style="margin-top:18px">Regards,<br>{e(sender_name)}<br>{e(college)}</p></div></div>"""
    return subject, text, html


class Mailer:
    """Opens one SMTP connection for a whole batch (or does nothing in demo mode)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.demo = is_demo_mode(cfg)
        self.server = None
        self.connect_error = None
        self.sender = cfg.get("SMTP_FROM") or cfg.get("SMTP_USER")

    def __enter__(self):
        if self.demo:
            return self
        cfg = self.cfg
        try:
            if cfg.get("SMTP_USE_SSL") or cfg["SMTP_PORT"] == 465:
                self.server = smtplib.SMTP_SSL(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20,
                                               context=ssl.create_default_context())
            else:
                self.server = smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20)
                if cfg.get("SMTP_USE_TLS"):
                    self.server.starttls(context=ssl.create_default_context())
            self.server.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
        except (smtplib.SMTPException, OSError) as exc:
            self.connect_error = f"Could not connect/login to SMTP server: {exc.__class__.__name__}"
            self.server = None
        return self

    def __exit__(self, *exc_info):
        if self.server:
            try:
                self.server.quit()
            except (smtplib.SMTPException, OSError):
                pass

    def send(self, to_addr, subject, text, html):
        """Returns (status, error) where status is 'sent', 'demo' or 'failed'."""
        if self.demo:
            return "demo", None
        if self.server is None:
            return "failed", self.connect_error
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, self.sender, to_addr
        msg.set_content(text)
        msg.add_alternative(html, subtype="html")
        try:
            self.server.send_message(msg)
            return "sent", None
        except (smtplib.SMTPException, OSError) as exc:
            return "failed", f"{exc.__class__.__name__}: {exc}"[:300]  # never includes the password


def send_semester_reports(db, semester, class_name, students, sender_name):
    """Email the report to each student and parent. Returns counts per status."""
    cfg = current_app.config
    counts = {"sent": 0, "demo": 0, "failed": 0}
    with Mailer(cfg) as mailer:
        for st in students:
            subjects = student_subject_stats(db, st["id"], semester["id"])
            summary = summarize(subjects)
            recipients = [("student", st["email"])]
            if st["parent_email"].lower() != st["email"].lower():  # don't send twice to the same address
                recipients.append(("parent", st["parent_email"]))
            for recipient_type, address in recipients:
                subject, text, html = build_report(st, class_name, semester, subjects, summary,
                                                   recipient_type, sender_name)
                status, error = mailer.send(address, subject, text, html)
                db.execute(
                    "INSERT INTO email_logs (student_id, student_name, semester_name, recipient, "
                    "recipient_type, subject, body_text, body_html, status, error) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (st["id"], st["name"], semester["name"], address, recipient_type,
                     subject, text, html, status, error))
                counts[status] += 1
    db.commit()
    return counts
