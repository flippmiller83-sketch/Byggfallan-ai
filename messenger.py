"""Messenger: verifiering + parsing. Ingen AI här – bara transport."""
import hashlib
import hmac
import json
from typing import Any

import config


def verify_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verifiera X-Hub-Signature-256 med app secret. Utan secret: avvisa i produktion,
    tillåt bara i mock-läge för lokala tester."""
    if not config.APP_SECRET:
        return config.AI_PROVIDER == "mock"
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        config.APP_SECRET.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header[7:])


def parse_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Plocka ut meddelanden ur Metas webhook-payload."""
    out = []
    for entry in payload.get("entry", []):
        for event in entry.get("messaging", []):
            if event.get("message", {}).get("is_echo"):
                continue
            sender = event.get("sender", {}).get("id")
            if not sender:
                continue
            postback = event.get("postback")
            if postback:
                # T.ex. "Kom igång"-knappen (payload GET_STARTED) – inget
                # message-objekt, hanteras som eget event.
                out.append(
                    {
                        "psid": sender,
                        "mid": None,
                        "text": None,
                        "attachments": [],
                        "postback": postback.get("payload", ""),
                    }
                )
                continue
            msg = event.get("message", {})
            if not msg:
                continue
            out.append(
                {
                    "psid": sender,
                    "mid": msg.get("mid"),
                    "text": msg.get("text"),
                    "attachments": msg.get("attachments", []),
                    # Snabbval (quick reply): kundens knapptryck kommer som ett
                    # vanligt meddelande med payload, t.ex. COMPARE_YES.
                    "quick_reply": (msg.get("quick_reply") or {}).get("payload", ""),
                }
            )
    return out


def pdf_attachments(event: dict[str, Any]) -> list[str]:
    """Returnera URL:er till PDF-bilagor. Länkarna upphör att gälla – hämta direkt."""
    urls = []
    for att in event.get("attachments", []):
        if att.get("type") == "file":
            url = att.get("payload", {}).get("url")
            if url:
                urls.append(url)
    return urls


def image_attachments(event: dict[str, Any]) -> list[str]:
    """URL:er till bildbilagor (foton/skärmbilder av offerten).
    Länkarna upphör att gälla – hämta direkt, som med PDF:er."""
    urls = []
    for att in event.get("attachments", []):
        if att.get("type") == "image":
            url = att.get("payload", {}).get("url")
            if url:
                urls.append(url)
    return urls
