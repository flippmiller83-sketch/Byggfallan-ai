"""Automatisk radering efter RETENTION_DAYS (standard 30 dagar).

Raderar original-PDF, rapport-PDF och den lagrade analysen (inkl.
extraherad text) för jobb äldre än gränsen. Loggar bara jobb-id,
filtyp och antal – aldrig personuppgifter, namn, adresser eller priser.

Körning:
    python -m app.retention [--days 30] [--dry-run]
    eller POST /admin/retention (admin-endpoint i app/main.py).
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config, store

log = logging.getLogger("byggfallan.retention")


def _cutoff(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def run_retention(days: int | None = None, dry_run: bool = False) -> dict:
    """Radera data äldre än `days` dagar. Returnerar antal per kategori."""
    days = config.RETENTION_DAYS if days is None else int(days)
    cutoff = _cutoff(days)
    store.init_db()
    db = Path(config.DATABASE_URL.replace("sqlite:///", ""))
    result = {"grans_dagar": days, "jobb_raderade": 0, "pdf_raderade": 0,
              "rapporter_raderade": 0, "bilder_raderade": 0, "torrkorning": dry_run}

    with sqlite3.connect(db) as c:
        rows = c.execute(
            "SELECT id, pdf_path, report_path, created_at, image_paths FROM jobs").fetchall()
        for job_id, pdf_path, report_path, created_at, image_paths in rows:
            try:
                created = datetime.fromisoformat(created_at)
            except (TypeError, ValueError):
                continue
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created >= cutoff:
                continue
            # Radera filer (bara inom STORAGE_DIR – aldrig utanför).
            for path_str, key in ((pdf_path, "pdf_raderade"),
                                  (report_path, "rapporter_raderade")):
                if not path_str:
                    continue
                p = Path(path_str)
                try:
                    if p.is_file() and config.STORAGE_DIR in p.resolve().parents:
                        if not dry_run:
                            p.unlink()
                        result[key] += 1
                except Exception:
                    log.warning("Kunde inte radera fil för jobb %s", job_id)
            # Radera offertfoton (samma 30-dagarsregel som PDF:erna).
            if image_paths:
                try:
                    img_list = json.loads(image_paths)
                except (TypeError, ValueError):
                    img_list = []
                for img_str in img_list:
                    p = Path(img_str)
                    try:
                        if p.is_file() and config.STORAGE_DIR in p.resolve().parents:
                            if not dry_run:
                                p.unlink()
                            result["bilder_raderade"] += 1
                    except Exception:
                        log.warning("Kunde inte radera bild för jobb %s", job_id)
            if not dry_run:
                c.execute(
                    "UPDATE jobs SET pdf_path='', report_path='', image_paths='', "
                    "analysis_json='', status='raderad' WHERE id=?", (job_id,))
            result["jobb_raderade"] += 1
        c.commit()

    # Föräldralösa filer i STORAGE_DIR (inget jobb i databasen).
    for pattern in ("*.pdf", "*.jpg", "*.png"):
        for p in config.STORAGE_DIR.glob(pattern):
            try:
                mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
            except OSError:
                continue
            if mtime < cutoff:
                if not dry_run:
                    p.unlink()
                if p.suffix == ".pdf":
                    result["rapporter_raderade" if p.name.endswith("-rapport.pdf")
                           else "pdf_raderade"] += 1
                else:
                    result["bilder_raderade"] += 1
                log.info("Raderade föräldralös fil: %s", p.name)

    log.info("Retention klar: %s", json.dumps(result, ensure_ascii=False))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Radera BYGGFÄLLAN-data äldre än RETENTION_DAYS.")
    parser.add_argument("--days", type=int, default=None,
                        help="Antal dagar att behålla (standard: RETENTION_DAYS från miljön, 30).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Visa vad som skulle raderas utan att radera något.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(run_retention(days=args.days, dry_run=args.dry_run),
                     ensure_ascii=False, indent=2))
