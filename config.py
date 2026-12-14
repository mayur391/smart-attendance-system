"""
Application configuration.

Settings are read from environment variables. For convenience, a file called
".env" in the project folder is also read (see .env.example). Passwords and
other secrets must NEVER be written directly in the code.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_env_file(path=BASE_DIR / ".env"):
    """A tiny .env reader (so beginners do not need an extra package).

    Lines look like KEY=value. Real environment variables always win.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    # --- Flask / security -------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8  # stay logged in for 8 hours

    # --- Database ---------------------------------------------------------
    DATABASE = os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "attendance.db"))
    SEED_DEMO_DATA = env_bool("SEED_DEMO_DATA", True)  # create sample data on first run

    # --- Branding / rules -------------------------------------------------
    APP_NAME = "Smart Attendance"
    COLLEGE_NAME = os.environ.get("COLLEGE_NAME", "Your College Name")
    ATTENDANCE_THRESHOLD = float(os.environ.get("ATTENDANCE_THRESHOLD", 75))  # minimum % required

    # --- Email (SMTP). If HOST/USER/PASSWORD are missing -> DEMO MODE ------
    SMTP_HOST = os.environ.get("SMTP_HOST", "")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))
    SMTP_USER = os.environ.get("SMTP_USER", "")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
    SMTP_FROM = os.environ.get("SMTP_FROM", "")  # defaults to SMTP_USER
    SMTP_USE_TLS = env_bool("SMTP_USE_TLS", True)   # STARTTLS (port 587)
    SMTP_USE_SSL = env_bool("SMTP_USE_SSL", False)  # implicit SSL (port 465)
    EMAIL_DEMO_MODE = env_bool("EMAIL_DEMO_MODE", False)  # force demo mode even if SMTP is set
