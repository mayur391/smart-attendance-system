# Smart Attendance Management System

A web app where teachers mark attendance by hand, the system calculates percentages automatically,
and semester reports can be emailed to students and their parents.

**Stack:** Flask (Python) · SQLite · Bootstrap 5 · Chart.js · SMTP (`smtplib`) · ReportLab (PDF)

---

## 1. Folder structure

```
smart_attendance/
├── run.py                 <- start the app with:  python run.py
├── config.py              <- settings (read from environment variables / .env)
├── requirements.txt       <- Python packages (Flask, ReportLab)
├── .env.example           <- copy to ".env" to configure email etc.
├── app/
│   ├── __init__.py        <- creates the Flask app, template filters, error pages
│   ├── db.py              <- SQLite connection + creates tables on first run
│   ├── schema.sql         <- all 6 tables (teachers, students, subjects, classes, attendance, semesters)
│   ├── seed.py            <- demo teacher, 16 students, attendance history
│   ├── auth.py            <- login / logout / change password
│   ├── security.py        <- login guards (role based) and CSRF protection
│   ├── teacher.py         <- every teacher page (students, marking, records, reports, emails, setup)
│   ├── student.py         <- every student page
│   ├── utils.py           <- small helpers (dates, validation)
│   ├── services/
│   │   ├── stats.py       <- ALL percentage calculations live here
│   │   ├── emailer.py     <- builds emails, sends via SMTP or shows them in DEMO mode
│   │   └── exports.py     <- CSV and PDF generation
│   ├── templates/         <- HTML pages (teacher/, student/, shared base layout)
│   └── static/            <- css/style.css, js/main.js, js/charts.js
├── instance/attendance.db <- SQLite database (created automatically)
└── tests/test_app.py      <- 35 automated tests
```

## 2. Run it in VS Code (step by step)

1. Install **Python 3.9+** (tick "Add Python to PATH" on Windows) and open the `smart_attendance` folder in VS Code (**File → Open Folder**).
2. Open the terminal: **Terminal → New Terminal**.
3. Create a virtual environment:
   - Windows: `python -m venv venv` then `venv\Scripts\activate`
   - macOS / Linux: `python3 -m venv venv` then `source venv/bin/activate`
4. Install the packages: `pip install -r requirements.txt`
5. Start the server: `python run.py`
6. Open **http://127.0.0.1:5000** in your browser.

The database and demo data are created automatically the first time. To reset everything, stop the
server, delete `instance/attendance.db` and run again.

> The pages load Bootstrap and Chart.js from a CDN, so the computer needs an internet connection
> (also during the demo).

## 3. Demo logins

| Role    | Login                     | Password     |
|---------|---------------------------|--------------|
| Teacher | `teacher@college.edu`     | `teacher123` |
| Student | roll no. `CSA001` (or `CSA002` … `CSA010`, `CSB001` … `CSB006`) | `student123` |

Choose the **Teacher** or **Student** tab on the login page. Some students are deliberately below 75 %
so the warnings and charts have something to show.

## 4. How to demo each requirement

| Requirement | Where |
|---|---|
| Login / logout, hashed passwords | Login page; logout button in the top bar (passwords stored with Werkzeug hashing) |
| Add / edit / delete / search students | Teacher → **Students** (search by name or roll number) |
| Mark attendance | Teacher → **Mark Attendance** → class, subject, date, period → *Load students* → Present/Absent → *Save attendance* |
| No duplicates | Saving the same class/subject/date/period again **updates** it; the database also has a UNIQUE rule |
| Edit attendance | Reopen the same session in *Mark Attendance*, or use **Daily Records** |
| Daily report | Teacher → **Daily Records** (filter by date, class, subject; export CSV/PDF) |
| Individual percentage | Teacher → Students → click a student |
| Semester report + email | Teacher → **Semester Reports** → choose semester/class → *Send emails* |
| Export CSV / PDF | Export buttons on Daily Records, Semester Reports, student pages |
| Student dashboard, charts, history, semesters | Log in as a student |

**Formula:** `Attendance % = (classes present ÷ classes conducted) × 100` – e.g. 35 of 40 = 87.5 %.
It is implemented once, in `app/services/stats.py`.

## 5. Email setup (optional)

With nothing configured the app runs in **DEMO MODE**: reports are generated and shown on the
**Email Log** page but nothing is sent. This is perfectly fine for a live demo.

To send real email:

1. Copy `.env.example` to `.env`.
2. Fill in `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` (never put them in the code).
   For Gmail, turn on 2-Step Verification and create an **App Password**; use that as `SMTP_PASSWORD`.
3. Restart the server. The banner switches from demo mode to live sending.

Set `EMAIL_DEMO_MODE=true` to force demo mode even when SMTP is configured.
Demo students have example addresses – replace them with real ones before a live send test.

## 6. Run the automated tests

```
pip install pytest
python -m pytest -q tests
```

## 7. Common problems

| Problem | Fix |
|---|---|
| `python` not found | Install Python and tick "Add to PATH", or try `python3` / `py` |
| `No module named flask` | Activate the virtual environment, then `pip install -r requirements.txt` |
| Port 5000 busy (macOS AirPlay) | `PORT=5001 python run.py` (Windows PowerShell: `$env:PORT=5001; python run.py`) |
| Page looks unstyled | No internet – Bootstrap/Chart.js come from a CDN |
