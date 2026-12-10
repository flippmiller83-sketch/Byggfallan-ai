"""Inställningar. Inga hemligheter i kod – allt via miljövariabler."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent  # flat layout: config.py ligger i /app
STORAGE_DIR = Path(os.environ.get("STORAGE_DIR", str(BASE_DIR / "data")))
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "")
APP_SECRET = os.environ.get("APP_SECRET", "")
PAGE_ACCESS_TOKEN = os.environ.get("PAGE_ACCESS_TOKEN", "")
AI_PROVIDER = os.environ.get("AI_PROVIDER", "mock")  # mock | openai | anthropic
AI_API_KEY = os.environ.get("AI_API_KEY", "")
AI_MODEL = os.environ.get("AI_MODEL", "")
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "30"))
MAX_PDF_MB = int(os.environ.get("MAX_PDF_MB", "10"))
MAX_PDF_PAGES = int(os.environ.get("MAX_PDF_PAGES", "30"))
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{STORAGE_DIR}/jobs.db")
# Appens publika adress – används när rapport-PDF:en skickas som fil via Messenger
# (Meta kräver en publik URL, inte en lokal sökväg). Ändra via secret PUBLIC_URL vid domänbyte.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://byggfallan-ai-wc4g0g.fly.dev")
