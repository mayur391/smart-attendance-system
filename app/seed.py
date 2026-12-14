"""
Demo data so the project can be shown immediately.

Creates: 1 teacher, 2 classes, 2 semesters, 8 subjects per class group,
16 students and a realistic attendance history (some students are
deliberately below 75% so warnings are visible).

All dates are relative to "today", so the demo always looks current.
"""
import random
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

TEACHER_EMAIL = "teacher@college.edu"
TEACHER_PASSWORD = "teacher123"
STUDENT_PASSWORD = "student123"

# (name, roll_no, probability that the student attends a class)
CLASS_A = [
    ("Aarav Patil", "CSA001", 0.95), ("Diya Kulkarni", "CSA002", 0.88),
    ("Rohan Deshmukh", "CSA003", 0.66), ("Sneha Joshi", "CSA004", 0.92),
    ("Vihaan Shah", "CSA005", 0.61), ("Ananya Iyer", "CSA006", 0.85),
    ("Kabir Mehta", "CSA007", 0.79), ("Isha Nair", "CSA008", 0.97),
    ("Arjun Reddy", "CSA009", 0.64), ("Meera Pawar", "CSA010", 0.90),
]
CLASS_B = [
    ("Siddharth Rao", "CSB001", 0.93), ("Priya Singh", "CSB002", 0.82),
    ("Rahul Verma", "CSB003", 0.58), ("Neha Gupta", "CSB004", 0.89),
    ("Karan Malhotra", "CSB005", 0.68), ("Pooja Bhat", "CSB006", 0.91),
]

CURRENT_SUBJECTS = [
    ("CS501", "Database Management Systems"), ("CS502", "Operating Systems"),
    ("CS503", "Computer Networks"), ("CS504", "Software Engineering"),
    ("CS505", "Web Technologies"),
]
PREVIOUS_SUBJECTS = [
    ("CS401", "Data Structures"), ("CS402", "Discrete Mathematics"),
    ("CS403", "Computer Organization"),
]


def _weekdays(start, end):
    day = start
    while day <= end:
        if day.weekday() < 5:  # Monday-Friday
            yield day
        day += timedelta(days=1)


def seed_demo_data(db):
    rng = random.Random(2026)  # fixed seed -> same demo data every time
    today = date.today()
    teacher_hash = generate_password_hash(TEACHER_PASSWORD)
    student_hash = generate_password_hash(STUDENT_PASSWORD)  # salt is inside the hash, reuse is fine

    # --- teacher ------------------------------------------------------------
    cur = db.execute(
        "INSERT INTO teachers (name, email, password_hash) VALUES (?, ?, ?)",
        ("Prof. Anita Sharma", TEACHER_EMAIL, teacher_hash),
    )
    teacher_id = cur.lastrowid

    # --- semesters ----------------------------------------------------------
    prev_start, prev_end = today - timedelta(days=290), today - timedelta(days=111)
    cur_start, cur_end = today - timedelta(days=110), today + timedelta(days=50)
    prev_sem = db.execute(
        "INSERT INTO semesters (name, start_date, end_date, is_current) VALUES (?, ?, ?, 0)",
        ("Semester 4", prev_start.isoformat(), prev_end.isoformat()),
    ).lastrowid
    cur_sem = db.execute(
        "INSERT INTO semesters (name, start_date, end_date, is_current) VALUES (?, ?, ?, 1)",
        ("Semester 5", cur_start.isoformat(), cur_end.isoformat()),
    ).lastrowid
    sem_info = {prev_sem: (prev_start, prev_end), cur_sem: (cur_start, cur_end)}

    # --- classes, students, subjects ---------------------------------------
    rows = []  # attendance rows to insert at the end
    for class_name, students in (("CSE-A", CLASS_A), ("CSE-B", CLASS_B)):
        class_id = db.execute(
            "INSERT INTO classes (name, department) VALUES (?, ?)",
            (class_name, "Computer Science & Engineering"),
        ).lastrowid

        student_ids = []
        for name, roll, probability in students:
            first, last = name.lower().split()
            student_id = db.execute(
                "INSERT INTO students (name, roll_no, class_id, email, parent_email, password_hash) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, roll, class_id, f"{first}.{last}@student.example.com",
                 f"parent.{first}.{last}@example.com", student_hash),
            ).lastrowid
            student_ids.append((student_id, probability))

        for semester_id, subject_list in ((prev_sem, PREVIOUS_SUBJECTS), (cur_sem, CURRENT_SUBJECTS)):
            start, end = sem_info[semester_id]
            for index, (code, subject_name) in enumerate(subject_list):
                subject_id = db.execute(
                    "INSERT INTO subjects (code, name, class_id, semester_id) VALUES (?, ?, ?, ?)",
                    (code, subject_name, class_id, semester_id),
                ).lastrowid

                # pick roughly one third of all weekdays as class sessions
                days = [d for d in _weekdays(start, min(end, today)) if rng.random() < 0.34]
                if semester_id == cur_sem and index < 2 and today not in days:
                    days.append(today)  # so "today's summary" is never empty

                period = index + 1  # each subject has a fixed period, like a timetable
                for day in days:
                    for student_id, probability in student_ids:
                        chance = min(0.99, max(0.3, probability + rng.uniform(-0.06, 0.06)))
                        status = "Present" if rng.random() < chance else "Absent"
                        rows.append((student_id, class_id, subject_id, day.isoformat(),
                                     period, status, teacher_id))

    db.executemany(
        "INSERT INTO attendance (student_id, class_id, subject_id, attendance_date, period, status, marked_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    db.commit()
