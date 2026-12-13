"""FastAPI-app: Messenger-webhook + jobbflöde + granskningskö.
Flöde per jobb: mottagen -> laddar ner -> extraherar -> analyserar
-> skickad (automatiskt utskick sedan 2026-12-10, ingen manuell granskning före leverans).
När Stripe-nycklar finns (PAYMENTS_ENABLED): PDF -> betalningslänk 50 kr (Swish)
-> betald (webhook) -> analys -> skickad. Utan nycklar är tjänsten gratis som idag.
Adminvyn visar alla jobb i efterhand. Betalning är avstängd i prototypen."""
import html
import json
import logging
from pathlib import Path

log = logging.getLogger("byggfallan.main")

from fastapi import FastAPI, File, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

import chat, config, delivery, messenger, places, retention, store, stripe_pay, upload
from ai_engine import Analysis, Finding, analyze, analyze_images
from compare import compare
from pdf_intake import PdfError, download_image, download_pdf, extract_text, render_pdf_pages
from report import generate_comparison_report, generate_report

app = FastAPI(title="BYGGFÄLLAN AI – prototyp")

SECTIONS = [
    ("materialkostnader", "Materialkostnader"),
    ("arbetskostnader", "Arbetskostnader"),
    ("saknade_arbetsmoment", "Saknade arbetsmoment"),
    ("risker", "Risker"),
]


def analysis_from_dict(d: dict | None) -> Analysis | None:
    """Bygg ett Analysis-objekt från lagrad JSON (samma validering som i compare)."""
    if not d:
        return None

    def _f(lst):
        out = []
        for x in lst or []:
            if isinstance(x, str):
                out.append(Finding(rubrik=x[:200], beskrivning=x[:1000],
                                   kalla="saknas i offerten", konfidens="lag",
                                   typ="osaker"))
                continue
            out.append(Finding(**{k: v for k, v in x.items()
                                  if k in ("rubrik", "beskrivning", "kalla",
                                           "konfidens", "typ", "sida", "citat")}))
        return out

    return Analysis(
        sammanfattning=str(d.get("sammanfattning", "")),
        materialkostnader=_f(d.get("materialkostnader")),
        arbetskostnader=_f(d.get("arbetskostnader")),
        saknade_arbetsmoment=_f(d.get("saknade_arbetsmoment")),
        risker=_f(d.get("risker")),
        fragor_att_stalla=[str(x) for x in d.get("fragor_att_stalla", []) or []],
        osakra_bedomningar=[str(x) for x in d.get("osakra_bedomningar", []) or []],
        location_text=str(d.get("location_text", "") or ""),
    )


@app.get("/")
def root():
    return {"ok": True, "service": "BYGGFALLAN AI – prototyp"}


@app.get("/health")
def health():
    return {"ok": True, "provider": config.AI_PROVIDER, "payments_enabled": config.PAYMENTS_ENABLED,
            "build": "2026-12-13-chattfirmor"}


@app.get("/ladda-upp/{token}")
def upload_form(token: str):
    job_id = upload.verify_upload_token(token)
    if not job_id:
        return Response(content="Länken är ogiltig eller har gått ut (24 h).", status_code=403)
    return HTMLResponse(
        f"<html><body><h1>BYGGFÄLLAN – Ladda upp offert</h1>"
        f"<p>Ärende {html.escape(job_id)}. Bara PDF, max 10 MB. Filen sparas max 30 dagar och raderas automatiskt.</p>"
        f"<form method='post' action='/ladda-upp/{token}' enctype='multipart/form-data'>"
        f"<input type='file' name='file' accept='.pdf'><button type='submit'>Ladda upp</button></form>"
        f"</body></html>")


@app.post("/ladda-upp/{token}")
async def upload_file(token: str, file: UploadFile = File(...)):
    """Ta emot en PDF via signerad länk, analysera den och lägg den i granskningskön."""
    job_id = upload.verify_upload_token(token)
    if not job_id:
        return Response(content="Länken är ogiltig eller har gått ut (24 h).", status_code=403)
    job = store.get_job(job_id)
    if not job:
        return Response(content="Ärendet hittades inte.", status_code=404)
    filename = (file.filename or "").lower()
    if not filename.endswith(".pdf"):
        return Response(content="Bara PDF-filer accepteras.", status_code=400)

    pdf_path = config.STORAGE_DIR / f"{job_id}.pdf"
    max_bytes = config.MAX_PDF_MB * 1024 * 1024
    size = 0
    try:
        with open(pdf_path, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    out.close()
                    pdf_path.unlink(missing_ok=True)
                    return Response(
                        content=f"Filen är för stor (max {config.MAX_PDF_MB} MB).",
                        status_code=413)
                out.write(chunk)
        with open(pdf_path, "rb") as fh:
            header_ok = fh.read(4) == b"%PDF"
        if size == 0 or not header_ok:
            pdf_path.unlink(missing_ok=True)
            return Response(content="Filen är inte en giltig PDF.", status_code=400)
    except Exception:
        pdf_path.unlink(missing_ok=True)
        return Response(content="Uppladdningen misslyckades – försök igen.", status_code=500)

    # Virusskanning: ClamAV är inte installerat i prototypen – markeras som
    # kvarstående gap i docs-drift.md. Filen körs aldrig, bara läses som PDF.
    store.update_job(job_id, "extraherar", pdf_path=str(pdf_path))
    try:
        extracted = extract_text(pdf_path)
    except PdfError as e:
        store.update_job(job_id, "fel")
        return Response(content=f"PDF:en kunde inte läsas: {e}", status_code=400)
    if extracted["needs_ocr"]:
        store.update_job(job_id, "needs_review")
        return HTMLResponse(
            f"<html><body><h1>Tack – filen är mottagen</h1>"
            f"<p>Ärende {html.escape(job_id)}: PDF:en verkar vara inskannad (ingen text). "
            f"Skicka gärna en text-PDF, så blir granskningen säkrare. "
            f"Ärendet ligger i granskningskön.</p></body></html>")
    try:
        analysis = analyze(extracted["text"], provider=config.AI_PROVIDER,
                           api_key=config.AI_API_KEY)
    except Exception as e:  # noqa: BLE001 – skicka aldrig påhittat svar
        store.update_job(job_id, "fel")
        return Response(content=f"Analysen misslyckades: {e}", status_code=500)
    report_path = config.STORAGE_DIR / f"{job_id}-rapport.pdf"
    generate_report(analysis, report_path, job_id=job_id)
    store.update_job(job_id, "needs_review", report_path=str(report_path),
                     analysis_json=json.dumps(analysis.to_dict(), ensure_ascii=False))
    # Automatiskt utskick (beslut 2026-12-10): rapporten skickas direkt till kunden.
    delivery.send_text(job["psid"], "Din granskning är klar – här är rapporten.")
    delivery.send_file(job["psid"], str(report_path))
    store.update_job(job_id, "skickad")
    return HTMLResponse(
        f"<html><body><h1>Tack – offerten är mottagen</h1>"
        f"<p>Ärende {html.escape(job_id)}. {extracted['page_count']} sidor, "
        f"{extracted['char_count']} tecken lästa. Rapporten har skickats till dig i Messenger. "
        f"Filen raderas automatiskt efter {config.RETENTION_DAYS} dagar.</p>"
        f"</body></html>")


@app.post("/compare/{job_a}/{job_b}")
def compare_jobs(job_a: str, job_b: str):
    """Jämför två offerter (två jobb) – returnerar Comparison. Kräver att båda analyserats."""
    def _load(job_id: str) -> Analysis:
        job = store.get_job(job_id)
        if not job or not job.get("analysis"):
            raise ValueError(f"Jobb {job_id} saknar analys")
        analysis = analysis_from_dict(job["analysis"])
        if analysis is None:
            raise ValueError(f"Jobb {job_id} saknar analys")
        return analysis
    try:
        result = compare(_load(job_a), _load(job_b), label_a=f"Offert {job_a}", label_b=f"Offert {job_b}")
    except ValueError as e:
        return Response(content=str(e), status_code=404)
    return result.to_dict()


@app.get("/messenger/webhook")
def webhook_verify(hub_mode: str = "", hub_verify_token: str = "", hub_challenge: str = ""):
    if hub_mode == "subscribe" and hub_verify_token == config.VERIFY_TOKEN:
        return Response(content=hub_challenge, media_type="text/plain")
    return Response(content="Forbidden", status_code=403)


@app.post("/messenger/webhook")
async def webhook_receive(request: Request):
    raw = await request.body()
    if not messenger.verify_signature(raw, request.headers.get("X-Hub-Signature-256")):
        return Response(content="Ogiltig signatur", status_code=403)
    payload = await request.json()
    # Svara 200 direkt – bearbetning sker efteråt (i prototypen synkront per jobb,
    # i produktion via kö/worker).
    for event in messenger.parse_events(payload):
        try:
            process_event(event)
        except Exception as e:  # noqa: BLE001 – ett trasigt event får aldrig ta ner hela webhooken
            log.exception("Fel vid bearbetning av Messenger-event: %s", e)
    return JSONResponse({"ok": True})


def analyze_and_send(job_id: str) -> bool:
    """Analysera jobbets PDF, generera rapport och skicka den i Messenger.
    Används både från gratisflödet (process_event) och efter bekräftad
    Stripe-betalning (webhooken). Returnerar True vid lyckat utskick."""
    job = store.get_job(job_id)
    if not job or (not job.get("pdf_path") and not job.get("image_paths")):
        log.error("analyze_and_send: jobb %s saknas eller saknar underlag", job_id)
        return False
    psid = job["psid"]
    try:
        if job.get("pdf_path"):
            pdf_path = Path(job["pdf_path"])
            extracted = extract_text(pdf_path)
            if extracted["needs_ocr"]:
                # Inskannad PDF utan text: rendera sidorna till bilder och
                # läs dem med bildanalysen i stället för att ge upp.
                if config.AI_PROVIDER != "openai":
                    delivery.send_text(psid, "PDF:en verkar vara inskannad (ingen text). Skicka gärna en text-PDF eller foton av sidorna, så blir granskningen säkrare.")
                    store.update_job(job_id, "needs_review")
                    return False
                img_paths = render_pdf_pages(pdf_path, config.STORAGE_DIR, job_id)
                store.update_job(job_id, "analyserar",
                                 image_paths=json.dumps([str(p) for p in img_paths]))
                analysis = analyze_images(img_paths, provider=config.AI_PROVIDER, api_key=config.AI_API_KEY)
            else:
                analysis = analyze(extracted["text"], provider=config.AI_PROVIDER, api_key=config.AI_API_KEY)
        else:
            img_paths = [Path(p) for p in json.loads(job["image_paths"])]
            analysis = analyze_images(img_paths, provider=config.AI_PROVIDER, api_key=config.AI_API_KEY)
        # Firmor i närheten (2026-12-13): står en plats i offerten slår vi upp
        # tre firmor till rapporten. Uppslagningen får aldrig stoppa rapporten
        # – places.find_firms returnerar tom lista vid varje problem.
        firms = places.find_firms(analysis.location_text) if analysis.location_text else []
        report_path = config.STORAGE_DIR / f"{job_id}-rapport.pdf"
        generate_report(analysis, report_path, job_id=job_id, firms=firms)
        store.update_job(job_id, "needs_review", report_path=str(report_path),
                         analysis_json=json.dumps(analysis.to_dict(), ensure_ascii=False))
        # Automatiskt utskick (beslut 2026-12-10): rapporten skickas direkt till kunden,
        # ingen manuell granskning före leverans. Philip får en dagsrapport om antal skickade.
        delivery.send_text(psid, "Din granskning är klar – här är rapporten.")
        delivery.send_file(psid, str(report_path))
        store.update_job(job_id, "skickad")
        if not analysis.location_text:
            # Ingen plats i offerten -> ingen firmasektion. Berätta kort hur
            # kunden får med lokala firmor nästa gång.
            delivery.send_text(psid, chat.LOCATION_HINT)
        return True
    except PdfError as e:
        log.exception("PDF-fel i ärende %s: %s", job_id, e)
        store.update_job(job_id, "fel")
        delivery.send_text(psid, f"Jag kunde inte läsa PDF:en: {e}")
        return False
    except Exception as e:  # noqa: BLE001 – logga, skicka aldrig påhittat svar
        log.exception("Analysfel i ärende %s: %s", job_id, e)
        store.update_job(job_id, "fel")
        delivery.send_text(psid, "Något gick fel i granskningen. Jag har inte skickat någon rapport – en människa tittar på ärendet.")
        return False


def _maybe_offer_comparison(psid: str, prev_job: dict | None,
                            new_job_id: str, sent_ok: bool) -> None:
    """Två-offert-jämförelse (2026-12-13): efter en lyckad granskning av en
    ny offert från en kund som redan har en färdig granskning – fråga med
    snabbval om offerterna ska jämföras. Finns inget tidigare jobb kvar
    (t.ex. efter omstart utan volym) ställs ingen fråga."""
    if not sent_ok or not prev_job:
        return
    store.set_pending_compare(psid, new_job_id, prev_job["id"])
    delivery.send_quick_replies(
        psid, chat.COMPARE_QUESTION,
        [("Ja, jämför", chat.COMPARE_YES), ("Nej tack", chat.COMPARE_NO)])


def handle_compare_answer(psid: str, yes: bool) -> None:
    """Kunden svarade på jämförelsefrågan (snabbval, postback eller text)."""
    pending = store.pop_pending_compare(psid)
    if not pending:
        delivery.send_text(psid, chat.COMPARE_STALE)
        return
    if not yes:
        delivery.send_text(psid, chat.COMPARE_NO_REPLY)
        return
    try:
        job_a = store.get_job(pending["prev_job_id"])
        job_b = store.get_job(pending["new_job_id"])
        a = analysis_from_dict(job_a.get("analysis") if job_a else None)
        b = analysis_from_dict(job_b.get("analysis") if job_b else None)
        if a is None or b is None:
            # Jobben kan ha försvunnit vid en omstart (ingen persistent volym).
            delivery.send_text(psid, chat.COMPARE_GONE)
            return
        result = compare(a, b, label_a="din första offert",
                         label_b="din andra offert")
        comp_path = config.STORAGE_DIR / f"{pending['new_job_id']}-jamforelse.pdf"
        generate_comparison_report(result, comp_path,
                                   job_id_a=pending["prev_job_id"],
                                   job_id_b=pending["new_job_id"])
        delivery.send_text(psid, chat.COMPARE_INTRO)
        delivery.send_file(psid, str(comp_path))
    except Exception:  # noqa: BLE001 – kunden ska aldrig mötas av tystnad
        log.exception("Jämförelsefel för avsändare %s", psid)
        delivery.send_text(psid, chat.COMPARE_FAILED)


def handle_firms_chat(psid: str, text: str) -> bool:
    """Firmor i närheten direkt i chatten (2026-12-13). Returnerar True om
    meddelandet hanterades här – då ska AI-chatten INTE också svara på samma
    meddelande. Uppslagningen sker alltid i kod via places.find_firms;
    AI:n namnger aldrig firmor själv.

    Flöde: frågar kunden om firmor utan plats -> fråga efter ort/postnummer
    och spara en väntande platsfråga. Svarar kunden med en plats (postnummer,
    "bor i X", "nära X" eller bara ortnamnet) -> slå upp och svara med
    firmorna. En väntande platsfråga som besvaras med något annat än en
    plats rensas och meddelandet släpps igenom till vanlig chatt."""
    location = chat.extract_location(text)
    if store.get_pending_location(psid):
        if not location and chat.looks_like_location_answer(text):
            location = " ".join(text.strip().split()).strip(" .!?")
        store.clear_pending_location(psid)
        if location:
            firms = places.find_firms(location)
            delivery.send_text(psid, chat.format_firms_reply(location, firms))
            return True
        return False
    if chat.asks_for_firms(text):
        if location:
            firms = places.find_firms(location)
            delivery.send_text(psid, chat.format_firms_reply(location, firms))
        else:
            store.set_pending_location(psid)
            delivery.send_text(psid, chat.LOCATION_ASK)
        return True
    return False


def process_event(event: dict) -> None:
    psid = event["psid"]
    payload = event.get("postback") or event.get("quick_reply") or ""
    if payload in (chat.COMPARE_YES, chat.COMPARE_NO):
        # Svar på jämförelsefrågan – hanteras före allt annat (även före
        # "Kom igång"-hälsningen, som också är en postback).
        handle_compare_answer(psid, payload == chat.COMPARE_YES)
        return
    if event.get("postback"):
        # T.ex. "Kom igång"-knappen: hälsa välkommen och förklara tjänsten.
        delivery.send_text(psid, chat.WELCOME)
        return
    urls = messenger.pdf_attachments(event)
    img_urls = messenger.image_attachments(event)
    if not urls and img_urls:
        # Foton/skärmbilder av offerten – många kunder har ingen PDF.
        prev_job = store.latest_completed_job(psid)
        job_id = store.create_job(psid)
        if config.PAYMENTS_ENABLED:
            delivery.send_text(psid, f"Tack, jag har fått dina bilder (ärende {job_id}).")
        else:
            delivery.send_text(psid, f"Tack, jag har fått dina bilder (ärende {job_id}). Granskar nu – tar vanligtvis 1–3 minuter.")
        try:
            img_paths = []
            for i, url in enumerate(img_urls[:10], start=1):
                dest = config.STORAGE_DIR / f"{job_id}-foto{i}.jpg"
                download_image(url, dest)
                img_paths.append(str(dest))
            store.update_job(job_id, "analyserar",
                             image_paths=json.dumps(img_paths))
            if config.PAYMENTS_ENABLED:
                # Betalflöde: samma som för PDF – analysen körs först när
                # Stripe-webhooken bekräftar betalningen.
                try:
                    session = stripe_pay.create_checkout_session(job_id)
                except Exception as e:  # noqa: BLE001 – kunden har inte debiterats
                    log.exception("Stripe-fel i ärende %s: %s", job_id, e)
                    store.update_job(job_id, "fel")
                    delivery.send_text(psid, "Något gick fel när betalningslänken skulle skapas. Försök igen om en stund – du har inte debiterats.")
                    return
                store.update_job(job_id, "vantar_betalning", stripe_session_id=session["id"])
                delivery.send_text(psid, f"Tack! Granskningen kostar {config.PRICE_SEK} kr. Betala med Swish här: {session['url']} – rapporten skickas automatiskt när betalningen är bekräftad.")
                return
            sent_ok = analyze_and_send(job_id)
            _maybe_offer_comparison(psid, prev_job, job_id, sent_ok)
        except PdfError as e:
            log.exception("Bildfel i ärende %s: %s", job_id, e)
            store.update_job(job_id, "fel")
            delivery.send_text(psid, f"Jag kunde inte läsa bilderna: {e}")
        except Exception as e:  # noqa: BLE001 – logga, skicka aldrig påhittat svar
            log.exception("Analysfel i ärende %s: %s", job_id, e)
            store.update_job(job_id, "fel")
            delivery.send_text(psid, "Något gick fel i granskningen. Jag har inte skickat någon rapport – en människa tittar på ärendet.")
        return
    if event.get("text") and not urls and not img_urls:
        # Svar på jämförelsefrågan kan komma som ren text ("Ja"/"Nej") om
        # kunden inte tryckte på snabbvalsknapparna.
        svar = event["text"].strip().lower().rstrip("!.")
        if svar in ("ja", "nej") and store.get_pending_compare(psid):
            handle_compare_answer(psid, svar == "ja")
            return
        # Firmor i närheten i chatten (2026-12-13): hanteras deterministiskt
        # i kod FÖRE AI-svaret, så att AI:n aldrig namnger firmor och kunden
        # inte får dubbla svar på samma meddelande. Skapa ett synligt jobb
        # precis som för andra textmeddelanden.
        if handle_firms_chat(psid, event["text"]):
            job_id = store.create_job(psid)
            store.update_job(job_id, "vantar_pdf")
            return
    if event.get("text") and not urls:
        # Textmeddelande utan PDF: skapa ett synligt jobb så det aldrig
        # försvinner spårlöst – Philip ser det i adminvyn. AI:n svarar på
        # frågor om tjänsten (chat.answer faller tillbaka på ett fast svar).
        job_id = store.create_job(psid)
        store.update_job(job_id, "vantar_pdf")
        delivery.send_text(psid, chat.answer(event["text"]))
        return
    if not urls:
        if event.get("attachments"):
            # Bilaga som inte är en PDF (t.ex. foto av offerten): be om PDF
            # i stället för att vara tyst.
            delivery.send_text(psid, chat.NOT_PDF)
        return
    prev_job = store.latest_completed_job(psid)
    job_id = store.create_job(psid)
    if config.PAYMENTS_ENABLED:
        delivery.send_text(psid, f"Tack, jag har fått din PDF (ärende {job_id}).")
    else:
        delivery.send_text(psid, f"Tack, jag har fått din PDF (ärende {job_id}). Granskar nu – tar vanligtvis 1–3 minuter.")
    try:
        pdf_path = config.STORAGE_DIR / f"{job_id}.pdf"
        download_pdf(urls[0], pdf_path)
        store.update_job(job_id, "extraherar", pdf_path=str(pdf_path))
        extracted = extract_text(pdf_path)
        if extracted["needs_ocr"]:
            delivery.send_text(psid, "PDF:en verkar vara inskannad (ingen text). Skicka gärna en text-PDF, så blir granskningen säkrare.")
            store.update_job(job_id, "needs_review")
            return
        if config.PAYMENTS_ENABLED:
            # Betalflöde: skapa checkout-session och vänta på betalning.
            # Analysen körs först när Stripe-webhooken bekräftar betalningen.
            try:
                session = stripe_pay.create_checkout_session(job_id)
            except Exception as e:  # noqa: BLE001 – kunden har inte debiterats
                log.exception("Stripe-fel i ärende %s: %s", job_id, e)
                store.update_job(job_id, "fel")
                delivery.send_text(psid, "Något gick fel när betalningslänken skulle skapas. Försök igen om en stund – du har inte debiterats.")
                return
            store.update_job(job_id, "vantar_betalning", stripe_session_id=session["id"])
            delivery.send_text(psid, f"Tack! Granskningen kostar {config.PRICE_SEK} kr. Betala med Swish här: {session['url']} – rapporten skickas automatiskt när betalningen är bekräftad.")
            return
        sent_ok = analyze_and_send(job_id)
        _maybe_offer_comparison(psid, prev_job, job_id, sent_ok)
    except PdfError as e:
        log.exception("PDF-fel i ärende %s: %s", job_id, e)
        store.update_job(job_id, "fel")
        delivery.send_text(psid, f"Jag kunde inte läsa PDF:en: {e}")
    except Exception as e:  # noqa: BLE001 – logga, skicka aldrig påhittat svar
        log.exception("Analysfel i ärende %s: %s", job_id, e)
        store.update_job(job_id, "fel")
        delivery.send_text(psid, "Något gick fel i granskningen. Jag har inte skickat någon rapport – en människa tittar på ärendet.")


@app.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    """Ta emot Stripe-events. Vid checkout.session.completed körs analysen
    och rapporten skickas. Svarar alltid 200 (även vid fel i analysen),
    annars spammar Stripe retries."""
    raw = await request.body()
    try:
        event = stripe_pay.verify_webhook(raw, request.headers.get("stripe-signature"))
    except ValueError as e:
        log.warning("Stripe-webhook avvisad: %s", e)
        return Response(content="Ogiltig signatur", status_code=400)
    if event.get("type") == "checkout.session.completed":
        session = event.get("data", {}).get("object", {}) or {}
        job_id = (session.get("metadata") or {}).get("job_id")
        if not job_id:
            log.warning("Stripe checkout.session.completed utan job_id i metadata")
        else:
            job = store.get_job(job_id)
            if job and job["status"] != "skickad":
                try:
                    analyze_and_send(job_id)
                except Exception as e:  # noqa: BLE001 – svara 200 ändå
                    log.exception("Fel vid analys efter betalning, ärende %s: %s", job_id, e)
    return JSONResponse({"ok": True})


@app.get("/betalning/klar", response_class=HTMLResponse)
def payment_done():
    return HTMLResponse(
        "<html><body><h1>Tack – betalningen är mottagen!</h1>"
        "<p>Granskningen startar nu och rapporten skickas strax till dig i Messenger.</p>"
        "</body></html>")


@app.get("/betalning/avbruten", response_class=HTMLResponse)
def payment_cancelled():
    return HTMLResponse(
        "<html><body><h1>Betalningen avbröts</h1>"
        "<p>Ingen betalning har dragits. Skicka PDF:en igen i Messenger om du vill försöka igen.</p>"
        "</body></html>")


@app.get("/admin/review")
def review_queue():
    return {"needs_review": store.list_needs_review()}


@app.get("/admin/jobs")
def all_jobs():
    """Alla jobb inkl. misslyckade – felsökning. Visar aldrig personuppgifter."""
    return {"jobs": store.list_all_jobs()}


@app.post("/admin/retention")
def retention_run(days: int | None = None, dry_run: bool = False):
    """Kör automatisk radering av data äldre än RETENTION_DAYS. Returnerar bara antal – inga personuppgifter."""
    return retention.run_retention(days=days, dry_run=dry_run)


@app.get("/admin", response_class=HTMLResponse)
def admin_view():
    jobs = store.list_all_jobs()
    rows = "".join(
        f"<tr><td>{html.escape(j['id'])}</td><td>{html.escape(j['status'])}</td><td>{html.escape(j['created_at'])}</td>"
        f"<td><a href='/admin/job/{html.escape(j['id'])}'>Granska</a></td></tr>" for j in jobs
    ) or "<tr><td colspan='4'>Inga jobb ännu – varken rapporter, textmeddelanden eller misslyckade försök.</td></tr>"
    betalning = (f"Betalning är PÅSLAGEN: {config.PRICE_SEK} kr per granskning via Stripe/Swish."
                 if config.PAYMENTS_ENABLED else "Betalning är avstängd (gratis testläge).")
    return f"""<html><head><title>BYGGFÄLLAN – Admin</title></head><body>
    <h1>BYGGFÄLLAN – Granskningskö</h1>
    <p>{betalning}</p>
    <p>Visar alla jobb: needs_review (väntar på granskning), vantar_pdf (textmeddelande utan PDF), vantar_betalning (väntar på Stripe-betalning), fel (något gick snett).</p>
    <table border='1'><tr><th>Ärende</th><th>Status</th><th>Skapad</th><th></th></tr>{rows}</table>
    <form method='post' action='/admin/retention'><button type='submit'>Kör radering av data äldre än 30 dagar</button></form>
    </body></html>"""


def _finding_fields(section: str, idx: int, f: dict) -> str:
    esc = html.escape
    conf = f.get("konfidens", "medel")
    typ = f.get("typ", "fakta")
    conf_opts = "".join(
        f"<option value='{v}'{' selected' if v == conf else ''}>{v}</option>"
        for v in ("hog", "medel", "lag"))
    typ_opts = "".join(
        f"<option value='{v}'{' selected' if v == typ else ''}>{v}</option>"
        for v in ("fakta", "uppskattning", "osaker"))
    return (
        f"<fieldset><legend>{esc(section)} #{idx + 1}</legend>"
        f"Rubrik:<br><input name='{section}_{idx}_rubrik' value='{esc(str(f.get('rubrik', '')))}' size='80'><br>"
        f"Beskrivning:<br><textarea name='{section}_{idx}_beskrivning' rows='3' cols='80'>{esc(str(f.get('beskrivning', '')))}</textarea><br>"
        f"Källa:<br><input name='{section}_{idx}_kalla' value='{esc(str(f.get('kalla', '')))}' size='80'><br>"
        f"Citat:<br><input name='{section}_{idx}_citat' value='{esc(str(f.get('citat', '')))}' size='80'><br>"
        f"Konfidens: <select name='{section}_{idx}_konfidens'>{conf_opts}</select> "
        f"Typ: <select name='{section}_{idx}_typ'>{typ_opts}</select>"
        f"</fieldset>")


@app.get("/admin/job/{job_id}", response_class=HTMLResponse)
def admin_job(job_id: str):
    job = store.get_job(job_id)
    if not job:
        return Response(content="Hittades inte", status_code=404)
    analysis = job.get("analysis") or {}
    sections_html = ""
    for key, label in SECTIONS:
        sections_html += f"<h2>{label}</h2>"
        for i, f in enumerate(analysis.get(key, []) or []):
            sections_html += _finding_fields(key, i, f)
    fragor = "\n".join(analysis.get("fragor_att_stalla", []) or [])
    osakra = "\n".join(analysis.get("osakra_bedomningar", []) or [])
    return f"""<html><head><title>Granska {html.escape(job_id)}</title></head><body>
    <h1>Ärende {html.escape(job_id)}</h1><p>Status: {html.escape(job['status'])}</p>
    <p>PDF: {html.escape(job.get('pdf_path') or '')}<br>Rapport: {html.escape(job.get('report_path') or '')}</p>
    <h2>Redigera granskningen</h2>
    <p>Ändra texten nedan och tryck "Spara ändringar". Rapport-PDF:en genereras om när du sedan godkänner.</p>
    <form method='post' action='/admin/job/{html.escape(job_id)}/edit'>
    Sammanfattning:<br><textarea name='sammanfattning' rows='4' cols='80'>{html.escape(str(analysis.get('sammanfattning', '')))}</textarea><br>
    {sections_html}
    <h2>Frågor att ställa till byggaren (en per rad)</h2>
    <textarea name='fragor_att_stalla' rows='5' cols='80'>{html.escape(fragor)}</textarea><br>
    <h2>Osäkra bedömningar (en per rad)</h2>
    <textarea name='osakra_bedomningar' rows='5' cols='80'>{html.escape(osakra)}</textarea><br>
    <button type='submit'>Spara ändringar</button></form>
    <form method='post' action='/admin/review/{html.escape(job_id)}/approve'><button type='submit'>Godkänn och skicka rapporten</button></form>
    <form method='post' action='/admin/review/{html.escape(job_id)}/reject'><button type='submit'>Avvisa (skicka ingen rapport)</button></form>
    <p><a href='/admin'>Tillbaka till kön</a></p></body></html>"""


@app.post("/admin/job/{job_id}/edit")
async def admin_edit(job_id: str, request: Request):
    job = store.get_job(job_id)
    if not job:
        return Response(content="Hittades inte", status_code=404)
    if job["status"] in ("skickad", "avvisad", "raderad"):
        return Response(content="Ärendet är redan avslutat och kan inte redigeras.", status_code=400)
    form = await request.form()
    data = dict(form)
    analysis = job.get("analysis") or {}
    new_analysis: dict = {
        "sammanfattning": str(data.get("sammanfattning", analysis.get("sammanfattning", "")))[:2000],
        "fragor_att_stalla": [l.strip() for l in str(data.get("fragor_att_stalla", "")).splitlines() if l.strip()],
        "osakra_bedomningar": [l.strip() for l in str(data.get("osakra_bedomningar", "")).splitlines() if l.strip()],
    }
    for key, _label in SECTIONS:
        # Om formuläret inte innehåller några fält för sektionen alls
        # (t.ex. partiell redigering) – behåll den ursprungliga sektionen.
        if not any(k.startswith(f"{key}_") for k in data):
            new_analysis[key] = analysis.get(key, [])
            continue
        findings = []
        i = 0
        while f"{key}_{i}_rubrik" in data:
            conf = str(data.get(f"{key}_{i}_konfidens", "medel"))
            typ = str(data.get(f"{key}_{i}_typ", "fakta"))
            findings.append({
                "rubrik": str(data.get(f"{key}_{i}_rubrik", ""))[:200],
                "beskrivning": str(data.get(f"{key}_{i}_beskrivning", ""))[:1000],
                "kalla": str(data.get(f"{key}_{i}_kalla", "saknas i offerten"))[:300],
                "konfidens": conf if conf in ("hog", "medel", "lag") else "medel",
                "typ": typ if typ in ("fakta", "uppskattning", "osaker") else "osaker",
                "sida": (analysis.get(key, [{}] * (i + 1))[i].get("sida")
                         if i < len(analysis.get(key, [])) else None),
                "citat": str(data.get(f"{key}_{i}_citat", ""))[:500],
            })
            i += 1
        new_analysis[key] = findings
    store.update_job(job_id, job["status"],
                     analysis_json=json.dumps(new_analysis, ensure_ascii=False))
    return JSONResponse({"ok": True, "job_id": job_id, "status": job["status"],
                         "meddelande": "Ändringarna är sparade. Rapport-PDF:en genereras om vid godkännande."})


@app.post("/admin/review/{job_id}/reject")
def reject(job_id: str):
    job = store.get_job(job_id)
    if not job:
        return Response(content="Hittades inte", status_code=404)
    store.update_job(job_id, "avvisad")
    delivery.send_text(job["psid"], "Tack för din offert. Vi kunde tyvärr inte granska den den här gången – en människa tittar på ärendet.")
    return {"ok": True, "job_id": job_id, "status": "avvisad"}


@app.get("/rapport/{job_id}")
def download_report(job_id: str):
    """Publik nedladdning av rapport-PDF:en (används vid leverans via Messenger)."""
    job = store.get_job(job_id)
    if not job or not job.get("report_path"):
        return Response(content="Rapporten hittades inte.", status_code=404)
    path = Path(job["report_path"])
    if not path.is_file():
        return Response(content="Rapporten hittades inte.", status_code=404)
    return FileResponse(path, media_type="application/pdf",
                        filename=f"byggfallan-rapport-{job_id}.pdf")


@app.post("/admin/review/{job_id}/approve")
def approve(job_id: str):
    job = store.get_job(job_id)
    if not job:
        return Response(content="Hittades inte", status_code=404)
    # Regenerera rapporten från den (eventuellt korrigerade) analysen.
    analysis = analysis_from_dict(job.get("analysis"))
    if analysis is not None:
        report_path = Path(job.get("report_path") or "") if job.get("report_path") else config.STORAGE_DIR / f"{job_id}-rapport.pdf"
        generate_report(analysis, report_path, job_id=job_id)
        store.update_job(job_id, job["status"], report_path=str(report_path))
        job = store.get_job(job_id)
    delivery.send_text(job["psid"], "Din granskning är klar – här är rapporten.")
    if job.get("report_path"):
        # Filen laddas upp till Meta och skickas som bilaga (se delivery.send_file).
        delivery.send_file(job["psid"], job["report_path"])
    store.update_job(job_id, "skickad")
    return {"ok": True, "job_id": job_id, "status": "skickad"}
