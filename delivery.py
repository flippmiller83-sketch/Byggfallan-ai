"""Leverans via Messenger Send API.
Utan PAGE_ACCESS_TOKEN: logg-stub (prototyp) – skickar ingenting på riktigt.
Access-token skickas som Authorization-header, aldrig som query-parameter,
så att den inte hamnar i loggar via URL:en vid fel.
Filer skickas via Metas Upload API (message_attachments) i stället för
URL-bilaga – Meta hämtar inte alltid externa URL:er korrekt.
"""
import json
import logging
from pathlib import Path

import httpx

import config

log = logging.getLogger("byggfallan.delivery")

GRAPH = "https://graph.facebook.com/v18.0"


def _headers() -> dict:
    return {"Authorization": f"Bearer {config.PAGE_ACCESS_TOKEN}"}


def _check(r: httpx.Response, what: str) -> None:
    if r.status_code >= 400:
        # Metas felbody (t.ex. (#100) ...) är avgörande vid felsökning – logga den.
        log.error("Meta API-fel %s %s: %s", r.status_code, what, r.text[:500])
    r.raise_for_status()


def send_text(psid: str, text: str) -> bool:
    if not config.PAGE_ACCESS_TOKEN:
        log.info("[STUB] Till %s: %s", psid, text)
        return True
    r = httpx.post(
        f"{GRAPH}/me/messages",
        headers=_headers(),
        json={"recipient": {"id": psid}, "message": {"text": text}},
        timeout=15,
    )
    _check(r, "send_text")
    return True


def send_quick_replies(psid: str, text: str, replies: list[tuple[str, str]]) -> bool:
    """Skicka ett textmeddelande med snabbvalsknappar (quick replies).
    replies = [(knapptext, payload), ...]. Används till jämförelsefrågan
    (2026-12-13): 'Vill du jämföra ...?' med Ja/Nej."""
    if not config.PAGE_ACCESS_TOKEN:
        log.info("[STUB] Snabbval till %s: %s | val: %s", psid, text,
                 ", ".join(f"{t}={p}" for t, p in replies))
        return True
    r = httpx.post(
        f"{GRAPH}/me/messages",
        headers=_headers(),
        json={"recipient": {"id": psid},
              "message": {"text": text,
                          "quick_replies": [
                              {"content_type": "text", "title": t[:20], "payload": p}
                              for t, p in replies]}},
        timeout=15,
    )
    _check(r, "send_quick_replies")
    return True


def send_file(psid: str, file_path: str) -> bool:
    """Ladda upp en lokal fil till Meta och skicka den som bilaga i Messenger."""
    path = Path(file_path)
    if not config.PAGE_ACCESS_TOKEN:
        log.info("[STUB] Fil till %s: %s", psid, file_path)
        return True
    if not path.is_file():
        raise FileNotFoundError(f"Rapportfilen saknas: {file_path}")
    # Steg 1: ladda upp filen, få ett attachment_id.
    with path.open("rb") as f:
        r = httpx.post(
            f"{GRAPH}/me/message_attachments",
            headers=_headers(),
            data={"message": json.dumps(
                {"attachment": {"type": "file", "payload": {"is_reusable": True}}})},
            files={"filedata": (path.name, f, "application/pdf")},
            timeout=60,
        )
    _check(r, "message_attachments")
    attachment_id = r.json().get("attachment_id")
    if not attachment_id:
        raise RuntimeError(f"Meta returnerade inget attachment_id: {r.text[:300]}")
    # Steg 2: skicka meddelandet med bilagan.
    r = httpx.post(
        f"{GRAPH}/me/messages",
        headers=_headers(),
        json={"recipient": {"id": psid},
              "message": {"attachment": {"type": "file",
                                         "payload": {"attachment_id": attachment_id}}}},
        timeout=15,
    )
    _check(r, "send_file")
    return True
