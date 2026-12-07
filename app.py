from __future__ import annotations

import hmac
import io
import json
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Callable

import pandas as pd
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from analysis import build_analysis_view, build_dashboard, load_dataset


# -----------------------------------------------------------------------------
# PATHS AND CONFIGURATION
# -----------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
INSTANCE_DIR = BASE_DIR / "instance"
DEMO_FILE = DATA_DIR / "demo_npk_data.csv"
ACTIVE_FILE = DATA_DIR / "active_dataset.csv"
ACTIVE_META_FILE = DATA_DIR / "active_dataset_meta.json"
DATABASE_FILE = INSTANCE_DIR / "users.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get(
        "SECRET_KEY",
        "development-only-change-this-secret-before-deployment",
    ),
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
)

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
ALLOWED_EXTENSIONS = {".csv"}


# -----------------------------------------------------------------------------
# DATABASE AND ACCOUNT HELPERS
# -----------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    """Open a SQLite connection with row access by column name."""
    conn = sqlite3.connect(DATABASE_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create the account table if it does not exist."""
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def login_required(view: Callable):
    """Protect a route so only signed-in users can access it."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in to access the research workspace.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def valid_next_url(target: str | None) -> bool:
    """Allow only local relative redirect paths after login."""
    return bool(target) and target.startswith("/") and not target.startswith("//")


def current_dataset_file() -> Path:
    return ACTIVE_FILE if ACTIVE_FILE.exists() else DEMO_FILE


def load_current_dataset():
    """Load the active dataset and restore metadata saved at upload time."""
    df, meta = load_dataset(current_dataset_file())
    meta["is_demo"] = not ACTIVE_FILE.exists()
    meta["source_name"] = "Synthetic demonstration dataset" if meta["is_demo"] else "Uploaded CSV dataset"

    if ACTIVE_META_FILE.exists() and ACTIVE_FILE.exists():
        try:
            saved = json.loads(ACTIVE_META_FILE.read_text(encoding="utf-8"))
            for key in ("raw_rows", "removed_rows", "source_name", "uploaded_at"):
                if key in saved:
                    meta[key] = saved[key]
        except (OSError, json.JSONDecodeError):
            pass

    return df, meta


# -----------------------------------------------------------------------------
# CSRF PROTECTION
# -----------------------------------------------------------------------------

@app.before_request
def protect_post_requests():
    """Require a session CSRF token for every form submission."""
    if request.method == "POST":
        expected = session.get("csrf_token", "")
        supplied = request.form.get("csrf_token", "")
        if not expected or not supplied or not hmac.compare_digest(expected, supplied):
            abort(400, description="Your form session expired. Please go back, refresh the page, and try again.")
    else:
        session.setdefault("csrf_token", secrets.token_urlsafe(32))


@app.context_processor
def inject_template_values():
    return {"csrf_token": session.get("csrf_token", "")}


# -----------------------------------------------------------------------------
# PUBLIC HOME, REGISTRATION, AND LOGIN
# -----------------------------------------------------------------------------

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not EMAIL_PATTERN.match(email) or len(email) > 254:
            flash("Enter a valid email address (maximum 254 characters), such as name@example.com.", "danger")
            return render_template("signup.html", email=email)

        if len(password) < 8 or len(password) > 256 or not any(c.islower() for c in password) or not any(c.isupper() for c in password) or not any(c.isdigit() for c in password):
            flash("Password must be 8–256 characters and include uppercase, lowercase, and a number.", "danger")
            return render_template("signup.html", email=email)

        if password != confirm_password:
            flash("Password and confirmation do not match. Please try again.", "danger")
            return render_template("signup.html", email=email)

        try:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                    (
                        email,
                        generate_password_hash(password),
                        datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    ),
                )
        except sqlite3.IntegrityError:
            flash("An account with that email already exists. Please sign in instead.", "warning")
            return render_template("signup.html", email=email)

        flash("Registration successful. You can now sign in.", "success")
        return redirect(url_for("login"))

    return render_template("signup.html", email="")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as conn:
            user = conn.execute(
                "SELECT id, email, password_hash FROM users WHERE email = ? COLLATE NOCASE",
                (email,),
            ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_email"] = user["email"]
            session["csrf_token"] = secrets.token_urlsafe(32)
            flash("Welcome back. You are signed in.", "success")
            target = request.args.get("next")
            return redirect(target if valid_next_url(target) else url_for("dashboard"))

        flash("Email or password is incorrect. Please check your details and try again.", "danger")
        return render_template("login.html", email=email)

    return render_template("login.html", email="")


# -----------------------------------------------------------------------------
# PROTECTED RESEARCH DASHBOARD AND ANALYSIS VIEW
# -----------------------------------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():
    try:
        df, meta = load_current_dataset()
        units = meta["units"]
        selected_unit = request.args.get("unit", "").strip()
        if selected_unit not in units:
            selected_unit = units[0] if len(units) == 1 else (units[0] if units else "Not stated in source")
        results = build_dashboard(df, meta, selected_unit)
        results["engineering_interpretation"] = meta.get("engineering_interpretation", "")
        return render_template(
            "dashboard.html",
            dashboard=results,
            units=units,
            selected_unit=selected_unit,
            meta=meta,
        )
    except Exception as exc:
        return render_template("dashboard.html", error=str(exc), dashboard=None, units=[], selected_unit="", meta={})


@app.route("/analysis")
@login_required
def analysis_view():
    try:
        df, meta = load_current_dataset()
        units = meta["units"]
        selected_unit = request.args.get("unit", "").strip()
        if selected_unit not in units:
            selected_unit = units[0] if len(units) == 1 else (units[0] if units else "Not stated in source")

        crop_options = sorted(df["crop"].dropna().astype(str).unique().tolist())
        selected_crop = request.args.get("crop", "All crop groups").strip()
        if selected_crop not in crop_options and selected_crop != "All crop groups":
            selected_crop = "All crop groups"

        view_data = build_analysis_view(df, meta, selected_unit, selected_crop)
        return render_template(
            "analysis_view.html",
            view_data=view_data,
            units=units,
            selected_unit=selected_unit,
            crop_options=crop_options,
            selected_crop=selected_crop,
            meta=meta,
        )
    except Exception as exc:
        return render_template("analysis_view.html", error=str(exc), view_data=None,
                               units=[], selected_unit="", crop_options=[],
                               selected_crop="All crop groups", meta={})


# -----------------------------------------------------------------------------
# AUTHENTICATED DATASET MANAGEMENT
# -----------------------------------------------------------------------------

@app.route("/upload", methods=["POST"])
@login_required
def upload():
    uploaded = request.files.get("dataset")
    unit_override = request.form.get("unit_override", "").strip()

    if not uploaded or not uploaded.filename:
        flash("Choose a CSV file first.", "warning")
        return redirect(url_for("dashboard"))

    safe_name = secure_filename(uploaded.filename)
    if Path(safe_name).suffix.lower() not in ALLOWED_EXTENSIONS:
        flash("Only CSV files are accepted.", "danger")
        return redirect(url_for("dashboard"))

    try:
        raw_bytes = uploaded.read()
        if not raw_bytes:
            raise ValueError("The selected CSV file is empty.")
        df, meta = load_dataset(io.BytesIO(raw_bytes), unit_override=unit_override)
        df.to_csv(ACTIVE_FILE, index=False)
        upload_meta = {
            "raw_rows": meta["raw_rows"],
            "removed_rows": meta["removed_rows"],
            "source_name": safe_name or "Uploaded CSV dataset",
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        ACTIVE_META_FILE.write_text(json.dumps(upload_meta, indent=2), encoding="utf-8")
        flash(f"Dataset uploaded successfully. {len(df):,} cleaned records are ready for analysis.", "success")
    except Exception as exc:
        flash(f"Could not process that CSV: {exc}", "danger")

    return redirect(url_for("dashboard"))


@app.route("/reset", methods=["POST"])
@login_required
def reset():
    for path in (ACTIVE_FILE, ACTIVE_META_FILE):
        if path.exists():
            path.unlink()
    flash("The app has returned to the synthetic demonstration dataset.", "info")
    return redirect(url_for("dashboard"))


# -----------------------------------------------------------------------------
# ABOUT / METHODOLOGY
# -----------------------------------------------------------------------------

@app.route("/about")
def about():
    return render_template("about.html")


# -----------------------------------------------------------------------------
# LOGOUT: CLEAR SESSION BEFORE SHOWING CONFIRMATION PAGE
# -----------------------------------------------------------------------------

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return render_template("signed_out.html")


@app.route("/health")
def health():
    return {"status": "ok", "project": "AGR-03 NPK Synergy Ratios"}


init_db()

if __name__ == "__main__":
    app.run(debug=True)
