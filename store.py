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
