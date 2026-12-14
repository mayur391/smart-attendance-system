"""Application factory: builds and configures the Flask app."""
import os
from datetime import date, datetime

from flask import Flask, current_app, render_template, request

from config import Config

from . import db as database
from .security import csrf_token, load_user, protect_csrf
from .services import emailer


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    os.makedirs(os.path.dirname(os.path.abspath(app.config["DATABASE"])), exist_ok=True)

    database.init_app(app)
    app.before_request(load_user)
    app.before_request(protect_csrf)

    from .auth import auth_bp
    from .student import bp as student_bp
    from .teacher import bp as teacher_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(teacher_bp)
    app.register_blueprint(student_bp)

    # ---- values available in every template ---------------------------------
    @app.context_processor
    def inject_globals():
        cfg = current_app.config
        return {"csrf_token": csrf_token, "app_name": cfg["APP_NAME"], "college_name": cfg["COLLEGE_NAME"],
                "threshold": cfg["ATTENDANCE_THRESHOLD"], "demo_mode": emailer.is_demo_mode(cfg),
                "today": date.today().isoformat()}

    @app.template_filter("pct")
    def fmt_pct(value):
        """87.5 -> '87.5', 100.0 -> '100', 66.67 -> '66.67'"""
        return f"{float(value or 0):.2f}".rstrip("0").rstrip(".")

    @app.template_filter("pct_class")
    def pct_class(value):
        """Bootstrap colour name for a percentage."""
        limit = current_app.config["ATTENDANCE_THRESHOLD"]
        value = float(value or 0)
        return "success" if value >= limit else "warning" if value >= limit - 10 else "danger"

    @app.template_filter("fmt_date")
    def fmt_date(value):
        try:
            return datetime.strptime(value, "%Y-%m-%d").strftime("%d %b %Y")
        except (TypeError, ValueError):
            return value or ""

    @app.template_filter("weekday")
    def weekday(value):
        try:
            return datetime.strptime(value, "%Y-%m-%d").strftime("%A")
        except (TypeError, ValueError):
            return ""

    @app.template_filter("fmt_datetime")
    def fmt_datetime(value):
        try:
            return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%d %b %Y, %H:%M")
        except (TypeError, ValueError):
            return value or ""

    @app.after_request
    def no_cache(response):
        """Do not let the browser cache logged-in pages (back button after logout)."""
        if not request.path.startswith("/static"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # ---- friendly error pages ---------------------------------------------
    def make_handler(code, title, default_message):
        def handler(error):
            message = getattr(error, "description", None) if code == 400 else default_message
            return render_template("error.html", code=code, title=title, message=message or default_message), code
        return handler

    app.register_error_handler(400, make_handler(400, "Request problem", "The request could not be processed."))
    app.register_error_handler(403, make_handler(403, "Access denied", "You do not have permission to view this page."))
    app.register_error_handler(404, make_handler(404, "Page not found", "The page you are looking for does not exist."))
    app.register_error_handler(500, make_handler(500, "Server error", "Something went wrong on our side."))

    with app.app_context():
        database.ensure_database()
    return app
