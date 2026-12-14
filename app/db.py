"""Database helpers (plain sqlite3 - no ORM, so every query is easy to read)."""
import sqlite3
from pathlib import Path

import click
from flask import current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def get_db():
    """Return the SQLite connection for the current request (created on first use)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row            # rows behave like dictionaries
        g.db.execute("PRAGMA foreign_keys = ON")  # enforce foreign keys
    return g.db


def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def ensure_database():
    """Create tables if needed and load demo data the very first time."""
    db = get_db()
    db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    has_teacher = db.execute("SELECT COUNT(*) FROM teachers").fetchone()[0] > 0
    if not has_teacher and current_app.config.get("SEED_DEMO_DATA", True):
        from .seed import seed_demo_data
        seed_demo_data(db)


def reset_db():
    """Delete everything and re-create the demo data."""
    db = get_db()
    db.executescript(
        """
        PRAGMA foreign_keys = OFF;
        DROP TABLE IF EXISTS email_logs;
        DROP TABLE IF EXISTS attendance;
        DROP TABLE IF EXISTS students;
        DROP TABLE IF EXISTS subjects;
        DROP TABLE IF EXISTS semesters;
        DROP TABLE IF EXISTS classes;
        DROP TABLE IF EXISTS teachers;
        PRAGMA foreign_keys = ON;
        """
    )
    ensure_database()


@click.command("reset-db")
def reset_db_command():
    """Command line:  flask --app run reset-db"""
    reset_db()
    click.echo("Database reset and demo data created.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(reset_db_command)
