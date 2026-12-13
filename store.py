"""Jobbstore (SQLite) + granskningskö. Sparar metadata, inte dokumenttext i loggar."""
import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import config

DB = Path(config.DATABASE_URL.replace("sqlite:///", ""))


def init_db() -> None:
    DB.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, psid TEXT, status TEXT, created_at TEXT,
            pdf_path TEXT, report_path TEXT, analysis_json TEXT,
            stripe_session_id TEXT, image_paths TEXT)""")
        # Migrering för databaser skapade före Stripe-stödet (2026-12-10).
        try:
            c.execute("ALTER TABLE jobs ADD COLUMN stripe_session_id TEXT")
        except sqlite3.OperationalError:
            pass  # Kolumnen finns redan.
        # Migrering för databaser skapade före bildstödet (2026-12-11).
        try:
            c.execute("ALTER TABLE jobs ADD COLUMN image_paths TEXT")
        except sqlite3.OperationalError:
            pass  # Kolumnen finns redan.
        # Väntande jämförelsefråga (2026-12-13): kunden har fått frågan om den
        # nya offerten ska jämföras med den förra och har inte svarat än.
        c.execute("""CREATE TABLE IF NOT EXISTS pending_compare (
            psid TEXT PRIMARY KEY, new_job_id TEXT, prev_job_id TEXT,
            created_at TEXT)""")
        # Väntande platsfråga (2026-12-13): kunden har frågat om firmor i
        # närheten i chatten men ännu inte uppgett ort/postnummer.
        c.execute("""CREATE TABLE IF NOT EXISTS pending_location (
            psid TEXT PRIMARY KEY, created_at TEXT)""")
        c.commit()


def create_job(psid: str) -> str:
    init_db()
    job_id = uuid.uuid4().hex[:12]
    with sqlite3.connect(DB) as c:
        c.execute("INSERT INTO jobs (id, psid, status, created_at, pdf_path, "
                  "report_path, analysis_json, stripe_session_id, image_paths) "
                  "VALUES (?,?,?,?,?,?,?,?,?)",
                  (job_id, psid, "mottagen", datetime.utcnow().isoformat(),
                   "", "", "", "", ""))
    return job_id


def update_job(job_id: str, status: str, **kw) -> None:
    init_db()
    with sqlite3.connect(DB) as c:
        for k, v in kw.items():
            c.execute(f"UPDATE jobs SET {k}=? WHERE id=?", (v, job_id))
        c.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))


def get_job(job_id: str) -> dict | None:
    init_db()
    with sqlite3.connect(DB) as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        return None
    return {"id": row[0], "psid": row[1], "status": row[2], "created_at": row[3],
            "pdf_path": row[4], "report_path": row[5],
            "analysis": json.loads(row[6]) if row[6] else None,
            "stripe_session_id": row[7] if len(row) > 7 else "",
            "image_paths": row[8] if len(row) > 8 else ""}


def list_needs_review() -> list[dict]:
    init_db()
    with sqlite3.connect(DB) as c:
        rows = c.execute("SELECT * FROM jobs WHERE status='needs_review'").fetchall()
    return [{"id": r[0], "psid": r[1], "status": r[2], "created_at": r[3],
             "pdf_path": r[4], "report_path": r[5],
             "image_paths": r[8] if len(r) > 8 else ""} for r in rows]


def list_all_jobs() -> list[dict]:
    """Alla jobb, nyast först – även misslyckade och textmeddelanden utan PDF.
    Adminvyn får aldrig dölja ett jobb som kom in."""
    init_db()
    with sqlite3.connect(DB) as c:
        rows = c.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 100").fetchall()
    return [{"id": r[0], "psid": r[1], "status": r[2], "created_at": r[3],
             "pdf_path": r[4], "report_path": r[5],
             "image_paths": r[8] if len(r) > 8 else ""} for r in rows]


def latest_completed_job(psid: str, exclude_id: str = "") -> dict | None:
    """Avsändarens senaste färdiga jobb (rapport skickad, analys finns).
    Används av två-offert-jämförelsen (2026-12-13): finns inget tidigare
    jobb kvar (t.ex. efter en omstart utan volym) returneras None och
    ingen jämförelsefråga ställs."""
    init_db()
    with sqlite3.connect(DB) as c:
        rows = c.execute(
            "SELECT * FROM jobs WHERE psid=? AND status IN ('skickad','needs_review') "
            "AND analysis_json IS NOT NULL AND analysis_json != '' "
            "ORDER BY created_at DESC", (psid,)).fetchall()
    for r in rows:
        if r[0] == exclude_id:
            continue
        return {"id": r[0], "psid": r[1], "status": r[2], "created_at": r[3],
                "pdf_path": r[4], "report_path": r[5],
                "analysis": json.loads(r[6]) if r[6] else None,
                "stripe_session_id": r[7] if len(r) > 7 else "",
                "image_paths": r[8] if len(r) > 8 else ""}
    return None


def set_pending_compare(psid: str, new_job_id: str, prev_job_id: str) -> None:
    init_db()
    with sqlite3.connect(DB) as c:
        c.execute("INSERT OR REPLACE INTO pending_compare "
                  "(psid, new_job_id, prev_job_id, created_at) VALUES (?,?,?,?)",
                  (psid, new_job_id, prev_job_id, datetime.utcnow().isoformat()))


def get_pending_compare(psid: str) -> dict | None:
    """Titta på den väntande jämförelsefrågan utan att radera den."""
    init_db()
    with sqlite3.connect(DB) as c:
        row = c.execute("SELECT new_job_id, prev_job_id FROM pending_compare "
                        "WHERE psid=?", (psid,)).fetchone()
    if not row:
        return None
    return {"new_job_id": row[0], "prev_job_id": row[1]}


def pop_pending_compare(psid: str) -> dict | None:
    """Hämta och radera avsändarens väntande jämförelsefråga (engångssvar)."""
    init_db()
    with sqlite3.connect(DB) as c:
        row = c.execute("SELECT new_job_id, prev_job_id FROM pending_compare "
                        "WHERE psid=?", (psid,)).fetchone()
        if row:
            c.execute("DELETE FROM pending_compare WHERE psid=?", (psid,))
    if not row:
        return None
    return {"new_job_id": row[0], "prev_job_id": row[1]}


def set_pending_location(psid: str) -> None:
    """Markera att kunden har fått frågan om ort/postnummer för firmor i
    närheten (chattfunktionen 2026-12-13) och inte svarat än."""
    init_db()
    with sqlite3.connect(DB) as c:
        c.execute("INSERT OR REPLACE INTO pending_location (psid, created_at) "
                  "VALUES (?,?)", (psid, datetime.utcnow().isoformat()))


def get_pending_location(psid: str) -> bool:
    """Väntar avsändaren på att uppge en plats för firmor i närheten?"""
    init_db()
    with sqlite3.connect(DB) as c:
        row = c.execute("SELECT psid FROM pending_location WHERE psid=?",
                        (psid,)).fetchone()
    return row is not None


def clear_pending_location(psid: str) -> None:
    """Rensa den väntande platsfrågan (besvarad eller inte längre aktuell)."""
    init_db()
    with sqlite3.connect(DB) as c:
        c.execute("DELETE FROM pending_location WHERE psid=?", (psid,))
