"""CSV and PDF export helpers (PDF is made with the 'reportlab' library)."""
import csv
import io
import re
from datetime import datetime
from xml.sax.saxutils import escape

from flask import Response, current_app
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TEAL = colors.HexColor("#0f766e")
ZEBRA = colors.HexColor("#f1f5f9")


def _filename(name, ext):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") + "." + ext


def _safe_cell(value):
    """Stop spreadsheet formula injection (a cell starting with = + - @ )."""
    if isinstance(value, str) and value != "-" and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


# ------------------------------------------------------------------ CSV -----
def csv_response(name, header, rows, preamble=None):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for line in preamble or []:
        writer.writerow([_safe_cell(c) for c in line])
    if preamble:
        writer.writerow([])
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe_cell(c) for c in row])
    data = "﻿" + buffer.getvalue()  # BOM so Excel opens UTF-8 correctly
    return Response(data, mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{_filename(name, "csv")}"'})


# ------------------------------------------------------------------ PDF -----
def _col_widths(header, rows, available):
    weights = []
    for i, h in enumerate(header):
        longest = max([len(str(h))] + [len(str(r[i])) for r in rows[:200]])
        weights.append(min(max(longest, 5), 32))
    scale = available / sum(weights)
    return [w * scale for w in weights]


def pdf_response(name, title, meta_lines, sections, wide=False):
    """sections = [(heading, header_row, data_rows), ...]"""
    buffer = io.BytesIO()
    page = landscape(A4) if wide else A4
    doc = SimpleDocTemplate(buffer, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm, title=title)
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["BodyText"], fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
    story = [Paragraph(escape(current_app.config["COLLEGE_NAME"]), styles["Heading3"]),
             Paragraph(escape(title), styles["Title"])]
    for line in meta_lines:
        story.append(Paragraph(escape(line), styles["BodyText"]))
    story.append(Spacer(1, 6 * mm))

    available = page[0] - 28 * mm
    for heading, header, rows in sections:
        if heading:
            story.append(Paragraph(escape(heading), styles["Heading4"]))
        if not rows:
            story.append(Paragraph("No records found.", styles["BodyText"]))
            story.append(Spacer(1, 4 * mm))
            continue
        data = [[Paragraph(escape(str(h)), head) for h in header]]
        data += [[Paragraph(escape(str(c)), cell) for c in row] for row in rows]
        table = Table(data, colWidths=_col_widths(header, rows, available), repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), TEAL),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story += [table, Spacer(1, 6 * mm)]

    stamp = datetime.now().strftime("%d %b %Y, %H:%M")

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(14 * mm, 9 * mm, f"Generated {stamp} - Smart Attendance Management System")
        canvas.drawRightString(page[0] - 14 * mm, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return Response(buffer.getvalue(), mimetype="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{_filename(name, "pdf")}"'})


def _pct(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") + "%"


# ------------------------------------------------- ready-made report types --
def student_report(fmt, student, groups):
    """One student's attendance. groups = [{name, subjects, summary}, ...] (one per semester)."""
    header = ["Code", "Subject", "Conducted", "Attended", "Absent", "Attendance %"]
    meta = [f"Student: {student['name']}   Roll No: {student['roll_no']}   Class: {student['class_name']}"]
    base = f"attendance_{student['roll_no']}"

    def subject_rows(group):
        rows = [[s["code"], s["name"], s["total"], s["present"], s["absent"],
                 _pct(s["percentage"]) if s["total"] else "-"] for s in group["subjects"]]
        t = group["summary"]
        rows.append(["", "OVERALL", t["total"], t["present"], t["absent"], _pct(t["percentage"])])
        return rows

    if fmt == "csv":
        rows = []
        for g in groups:
            for r in subject_rows(g):
                rows.append([g["name"]] + r)
        return csv_response(base, ["Semester"] + header, rows,
                            preamble=[["Student", student["name"]], ["Roll No", student["roll_no"]],
                                      ["Class", student["class_name"]]])
    sections = [(g["name"], header, subject_rows(g)) for g in groups]
    return pdf_response(base, "Student Attendance Report", meta, sections)


def student_history_report(fmt, student, rows):
    header = ["Date", "Period", "Semester", "Subject Code", "Subject", "Status"]
    data = [[r["attendance_date"], r["period"], r["semester_name"], r["subject_code"],
             r["subject_name"], r["status"]] for r in rows]
    base = f"attendance_history_{student['roll_no']}"
    if fmt == "csv":
        return csv_response(base, header, data, preamble=[["Student", student["name"]],
                                                          ["Roll No", student["roll_no"]]])
    meta = [f"Student: {student['name']}   Roll No: {student['roll_no']}",
            f"Total records: {len(data)}"]
    return pdf_response(base, "Attendance History", meta, [("", header, data)])


def class_semester_report(fmt, class_row, semester_row, report):
    subjects = report["subjects"]
    header = (["Roll No", "Student"] + [f"{s['code']} %" for s in subjects]
              + ["Conducted", "Attended", "Absent", "Overall %"])
    rows = []
    for st in report["students"]:
        rows.append([st["roll_no"], st["name"]]
                    + [(_pct(st["subjects"][s["id"]]["percentage"]) if st["subjects"][s["id"]]["total"] else "-")
                       for s in subjects]
                    + [st["total"], st["present"], st["absent"], _pct(st["percentage"]) if st["total"] else "-"])
    base = f"semester_report_{class_row['name']}_{semester_row['name']}"
    title = f"Semester Attendance Report - {class_row['name']} - {semester_row['name']}"
    if fmt == "csv":
        return csv_response(base, header, rows, preamble=[
            ["Class", class_row["name"]], ["Semester", semester_row["name"]],
            ["Minimum required %", current_app.config["ATTENDANCE_THRESHOLD"]]])
    legend = "Subjects: " + "; ".join(f"{s['code']} = {s['name']}" for s in subjects)
    return pdf_response(base, title, [legend], [("", header, rows)], wide=True)


def session_rows_report(fmt, title, rows, filters_text):
    header = ["Date", "Period", "Class", "Subject Code", "Subject", "Roll No", "Student", "Status"]
    data = [[r["attendance_date"], r["period"], r["class_name"], r["subject_code"], r["subject_name"],
             r["roll_no"], r["student_name"], r["status"]] for r in rows]
    if fmt == "csv":
        return csv_response("daily_attendance_report", header, data)
    return pdf_response("daily_attendance_report", title, [filters_text, f"Records: {len(data)}"],
                        [("", header, data)], wide=True)
