"""Small helpers: date parsing and form validation."""
import re
from datetime import date, datetime

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ROLL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/]{1,29}$")


def parse_date(text):
    """'2026-11-27' -> date object, or None when empty/invalid."""
    try:
        return datetime.strptime((text or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def is_email(text):
    return bool(EMAIL_RE.match(text or "")) and len(text) <= 120


def validate_student_form(db, form, student_id=None):
    """Validate the add/edit student form. Returns (clean_data, list_of_errors)."""
    data = {
        "name": " ".join(form.get("name", "").split()),
        "roll_no": form.get("roll_no", "").strip(),
        "class_id": form.get("class_id", "").strip(),
        "email": form.get("email", "").strip().lower(),
        "parent_email": form.get("parent_email", "").strip().lower(),
        "password": form.get("password", ""),
    }
    errors = []

    if not (2 <= len(data["name"]) <= 100):
        errors.append("Name must be between 2 and 100 characters.")

    if not ROLL_RE.match(data["roll_no"]):
        errors.append("Roll number must be 2-30 characters (letters, numbers, - _ /).")
    else:
        clash = db.execute(
            "SELECT id FROM students WHERE lower(roll_no) = lower(?) AND id IS NOT ?",
            (data["roll_no"], student_id),
        ).fetchone()
        if clash:
            errors.append(f"Roll number {data['roll_no']} is already registered.")

    if not data["class_id"].isdigit() or not db.execute(
        "SELECT 1 FROM classes WHERE id = ?", (data["class_id"],)
    ).fetchone():
        errors.append("Please select a valid class.")

    if not is_email(data["email"]):
        errors.append("Enter a valid student email address.")
    else:
        clash = db.execute(
            "SELECT id FROM students WHERE email = ? AND id IS NOT ?", (data["email"], student_id)
        ).fetchone()
        if clash:
            errors.append("That student email is already used by another student.")

    if not is_email(data["parent_email"]):
        errors.append("Enter a valid parent email address.")

    if student_id is None or data["password"]:
        if len(data["password"]) < 6:
            errors.append("Password must be at least 6 characters"
                          + ("." if student_id is None else " (or leave it blank to keep the old one)."))

    return data, errors
