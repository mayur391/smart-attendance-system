-- Smart Attendance Management System - database schema (SQLite)
-- Tables: teachers, classes, semesters, subjects, students, attendance (+ email_logs)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS teachers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS classes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,           -- e.g. "CSE-A"
    department TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS semesters (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,           -- e.g. "Semester 5"
    start_date TEXT NOT NULL,                  -- YYYY-MM-DD
    end_date   TEXT NOT NULL,
    is_current INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1))
);

CREATE TABLE IF NOT EXISTS subjects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL,                 -- e.g. "CS501"
    name        TEXT NOT NULL,
    class_id    INTEGER NOT NULL REFERENCES classes(id)   ON DELETE RESTRICT,
    semester_id INTEGER NOT NULL REFERENCES semesters(id) ON DELETE RESTRICT,
    UNIQUE (code, class_id)
);

CREATE TABLE IF NOT EXISTS students (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    roll_no       TEXT NOT NULL UNIQUE,
    class_id      INTEGER NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
    email         TEXT NOT NULL UNIQUE,
    parent_email  TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One row = one student in one class session.
-- A "session" is identified by (subject, date, period).
-- The UNIQUE constraint makes duplicate entries impossible.
CREATE TABLE IF NOT EXISTS attendance (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id      INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    class_id        INTEGER NOT NULL REFERENCES classes(id)  ON DELETE RESTRICT,
    subject_id      INTEGER NOT NULL REFERENCES subjects(id) ON DELETE RESTRICT,
    attendance_date TEXT NOT NULL,             -- YYYY-MM-DD
    period          INTEGER NOT NULL DEFAULT 1 CHECK (period BETWEEN 1 AND 10),
    status          TEXT NOT NULL CHECK (status IN ('Present', 'Absent')),
    marked_by       INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (student_id, subject_id, attendance_date, period)
);

CREATE INDEX IF NOT EXISTS idx_attendance_subject_date ON attendance (subject_id, attendance_date);
CREATE INDEX IF NOT EXISTS idx_attendance_student      ON attendance (student_id);
CREATE INDEX IF NOT EXISTS idx_attendance_date         ON attendance (attendance_date);

-- Every semester report email (sent, failed, or generated in demo mode) is logged here.
CREATE TABLE IF NOT EXISTS email_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id     INTEGER REFERENCES students(id) ON DELETE SET NULL,
    student_name   TEXT NOT NULL,
    semester_name  TEXT NOT NULL,
    recipient      TEXT NOT NULL,
    recipient_type TEXT NOT NULL CHECK (recipient_type IN ('student', 'parent')),
    subject        TEXT NOT NULL,
    body_text      TEXT NOT NULL,
    body_html      TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('sent', 'demo', 'failed')),
    error          TEXT,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
