# BYGGFÄLLAN AI – Prototyp
Modulär prototyp för Messenger + PDF-offertgranskning. Godkänd arkitektur 2026-12-09.

## Vad som finns här
- `app/main.py` – FastAPI-app, webhook + jobb-API + granskningskö
- `app/retention.py` – automatisk radering efter RETENTION_DAYS (30),
  körs som `python -m app.retention [--dry-run]` eller `POST /admin/retention`
- `app/upload.py` – signerad uppladdningslänk (HMAC, 24 h); `POST /ladda-upp/{token}`
  tar emot PDF max 10 MB, analyserar och lägger i granskningskön
- `app/config.py` – inställningar via miljövariabler, inga hemligheter i kod
- `app/messenger.py` – verifiering av Metas webhook-signatur, parsing av meddelanden/bilagor
- `app/pdf_intake.py` – nedladdning, validering, textextraktion (PyMuPDF, OCR-reserv markerad)
- `app/ai_engine.py` – analys med strukturerad output, hårda regler (inga påhittade priser/regler), mock-provider för offline-test + riktig LLM-provider när API-nyckel finns
- `app/report.py` – PDF-rapport på svenska, BYGGFÄLLAN-profil (mörk kolgrå / antikguld / vitt)
- `app/store.py` – SQLite-jobbstore + granskningskö, ingen dokumenttext i loggar
- `app/delivery.py` – Send API (riktig när Page Access Token finns, annars logg-stub)
- `tests/` – exempel-offert + end-to-end-test

## Admin – granska och korrigera
- `GET /admin` – granskningskö. `GET /admin/job/{id}` – redigera
  sammanfattning och bedömningar (rubrik, beskrivning, källa, citat,
  konfidens, typ) samt frågor och osäkra bedömningar.
- `POST /admin/job/{id}/edit` sparar ändringarna. `POST /admin/review/{id}/approve`
  genererar om rapport-PDF:en från den korrigerade analysen och skickar den.
  `POST /admin/review/{id}/reject` avvisar.
- `POST /admin/retention` kör radering av data äldre än 30 dagar.

## Driftsättning
- `Dockerfile` + `fly.toml` + `docs-drift.md` (hostingjämförelse, rekommenderat
  Fly.io Frankfurt) + `docs-meta-app.md` (checklista för Meta-appen).

## Köra lokalt
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # fyll i VERIFY_TOKEN, APP_SECRET, PAGE_ACCESS_TOKEN, AI_API_KEY vid behov
.venv/bin/uvicorn app.main:app --reload --port 8000
.venv/bin/python tests/run_e2e.py   # extraktion + mock-analys + rapport-PDF
```

## Webhook
- `GET /messenger/webhook?hub.mode=subscribe&hub.verify_token=...&hub.challenge=...` – verifiering
- `POST /messenger/webhook` – verifierar `X-Hub-Signature-256`, svarar 200 direkt, lägger jobbet i kö

## Viktigt
- Inga betalningar, ingen kunskapsbank (300 guider) i prototypen – bara seed.
- Varje rapport måste granskas innan den skickas (status `needs_review`).
- AI:n får aldrig hitta på marknadspriser eller byggregler. Se `app/ai_engine.py`.
- Original-PDF:er raderas efter `RETENTION_DAYS` (standard 30) – implementerat
  i `app/retention.py`, testat 2026-12-09 (gammalt jobb raderades, nytt lämnades orört).
