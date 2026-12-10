"""Säker uppladdning via separat länk (alternativ till direktbilaga i Messenger).
Undersökning 2026-12-09 – se docs/saker-uppladdning.md för jämförelsen.

Prototyp: signerad engångslänk, giltig 24 h, max 10 MB, bara PDF.
Token = HMAC(job_id + expiry, UPLOAD_SECRET). Ingen token = ingen uppladdning.
"""
import hashlib
import hmac
import time

from . import config

SECRET = config.APP_SECRET or "byt-ut-i-produktion"


def make_upload_token(job_id: str, ttl_seconds: int = 24 * 3600) -> str:
    expiry = int(time.time()) + ttl_seconds
    msg = f"{job_id}:{expiry}".encode()
    sig = hmac.new(SECRET.encode(), msg, hashlib.sha256).hexdigest()[:32]
    return f"{job_id}.{expiry}.{sig}"


def verify_upload_token(token: str) -> str | None:
    try:
        job_id, expiry, sig = token.split(".")
        if int(expiry) < int(time.time()):
            return None
        msg = f"{job_id}:{expiry}".encode()
        expected = hmac.new(SECRET.encode(), msg, hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(expected, sig):
            return None
        return job_id
    except Exception:
        return None
