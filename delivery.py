"""Leverans via Messenger Send API.
Utan PAGE_ACCESS_TOKEN: logg-stub (prototyp) – skickar ingenting på riktigt."""
import logging

import httpx

from . import config

log = logging.getLogger("byggfallan.delivery")


def send_text(psid: str, text: str) -> bool:
    if not config.PAGE_ACCESS_TOKEN:
        log.info("[STUB] Till %s: %s", psid, text)
        return True
    r = httpx.post(
        "https://graph.facebook.com/v18.0/me/messages",
        params={"access_token": config.PAGE_ACCESS_TOKEN},
        json={"recipient": {"id": psid}, "message": {"text": text}},
        timeout=15,
    )
    r.raise_for_status()
    return True


def send_file(psid: str, file_url: str) -> bool:
    if not config.PAGE_ACCESS_TOKEN:
        log.info("[STUB] Fil till %s: %s", psid, file_url)
        return True
    r = httpx.post(
        "https://graph.facebook.com/v18.0/me/messages",
        params={"access_token": config.PAGE_ACCESS_TOKEN},
        json={"recipient": {"id": psid},
              "message": {"attachment": {"type": "file",
                                         "payload": {"url": file_url, "is_reusable": True}}}},
        timeout=15,
    )
    r.raise_for_status()
    return True
