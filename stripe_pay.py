"""Betalning via Stripe Checkout (Swish).
Betalning är avstängd som standard – PAYMENTS_ENABLED är False tills
STRIPE_SECRET_KEY sätts som secret. Utan nycklar anropas inget härifrån.
"""
import hashlib
import hmac
import logging
import time

import stripe

import config

log = logging.getLogger("byggfallan.stripe_pay")


def create_checkout_session(job_id: str) -> dict:
    """Skapa en Stripe Checkout Session för en granskning (50 kr, Swish).
    Returnerar {"url": ..., "id": ...}. Kastar vid Stripe-fel."""
    stripe.api_key = config.STRIPE_SECRET_KEY
    session = stripe.checkout.Session.create(
        mode="payment",
        payment_method_types=["swish"],
        line_items=[{
            "price_data": {
                "currency": "sek",
                "unit_amount": config.PRICE_SEK * 100,
                "product_data": {"name": "Granskning av byggoffert – BYGGFÄLLAN"},
            },
            "quantity": 1,
        }],
        metadata={"job_id": job_id},
        success_url=f"{config.PUBLIC_URL.rstrip('/')}/betalning/klar",
        cancel_url=f"{config.PUBLIC_URL.rstrip('/')}/betalning/avbruten",
    )
    log.info("Checkout-session %s skapad för ärende %s", session.id, job_id)
    return {"url": session.url, "id": session.id}


def verify_webhook(payload: bytes, sig_header: str | None) -> dict:
    """Verifiera Stripe-Signature (HMAC SHA256, Stripe-standard) och returnera
    det parsade eventet. Kastar ValueError vid fel eller saknad signatur.
    Headerformat: t=<unix-tid>,v1=<hmac>. Signerad sträng: "<t>.<payload>"."""
    if not config.STRIPE_WEBHOOK_SECRET:
        raise ValueError("STRIPE_WEBHOOK_SECRET saknas – webhook kan inte verifieras")
    if not sig_header:
        raise ValueError("Stripe-Signature-header saknas")
    parts = dict(p.split("=", 1) for p in sig_header.split(",") if "=" in p)
    timestamp = parts.get("t")
    signatures = [v for k, v in
                  (p.split("=", 1) for p in sig_header.split(",") if "=" in p)
                  if k == "v1"]
    if not timestamp or not signatures:
        raise ValueError("Ogiltigt Stripe-Signature-format")
    # Stripe avvisar signaturer äldre än 5 minuter (replay-skydd).
    try:
        if abs(time.time() - int(timestamp)) > 300:
            raise ValueError("Stripe-signaturen är för gammal")
    except ValueError as e:
        if "för gammal" in str(e):
            raise
        raise ValueError("Ogiltig tidsstämpel i Stripe-Signature") from e
    signed = f"{timestamp}.".encode() + payload
    expected = hmac.new(config.STRIPE_WEBHOOK_SECRET.encode(),
                        signed, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise ValueError("Stripe-signaturen stämmer inte")
    import json
    return json.loads(payload.decode("utf-8"))
