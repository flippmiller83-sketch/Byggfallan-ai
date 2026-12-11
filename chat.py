"""Kundchatt i Messenger: svarar på textmeddelanden från kunder.

Tillagd 2026-12-11 på Philips förslag: i dag får en kund som skriver en
fråga bara en fast mening tillbaka. Nu svarar AI:n på frågor om tjänsten –
med samma hårda linje som resten av BYGGFÄLLAN AI:

- AI:n svarar BARA om tjänsten, utifrån faktablocket i systemprompten.
- Den ger ALDRIG byggråd, prisuppskattningar eller "normalpriser".
- Vet den inte: styr tillbaka till att bifoga offerten som PDF.
- Vid varje fel (mock-läge, ingen nyckel, API-fel): fast standardsvar –
  kunden ska aldrig mötas av tystnad.
"""
from __future__ import annotations

import logging
import os

import httpx

import config

log = logging.getLogger("byggfallan.chat")

WELCOME = (
    "Hej och välkommen till Byggfällan! Vi granskar byggofferter åt privatpersoner. "
    "Skicka din offert som PDF eller som tydliga foton av sidorna här i chatten, så går jag igenom pris, omfattning, "
    "material och garantier – och skickar en skriftlig rapport tillbaka hit i Messenger. "
    "Det brukar ta några minuter."
)

FALLBACK = (
    "Hej! Skicka din byggoffert som PDF eller som foton av sidorna här i Messenger, så granskar jag den och "
    "skickar rapporten tillbaka hit. Undrar du något om hur tjänsten fungerar, "
    "skriv din fråga här så svarar jag så gott jag kan."
)

NOT_PDF = (
    "Den bilagan kunde jag inte läsa. Skicka gärna offerten som PDF eller som "
    "tydliga foton av sidorna här i chatten – ett foto per sida, rakt uppifrån "
    "i bra ljus blir bäst."
)


def _price_line() -> str:
    if config.PAYMENTS_ENABLED:
        return (
            f"Granskningen kostar {config.PRICE_SEK} kr. Kunden betalar via en "
            "betalningslänk (Swish) som skickas när offerten har kommit in som PDF – "
            "rapporten skickas automatiskt när betalningen är bekräftad."
        )
    return "Just nu är granskningen gratis (testperiod)."


SYSTEM_PROMPT = """Du är kundassistent för Byggfällan i Facebook Messenger. Byggfällan är en oberoende tjänst som granskar byggofferter åt privatpersoner i Sverige.

FAKTA DU FÅR ANVÄNDA (och inget annat):
- Kunden skickar sin byggoffert som PDF eller som tydliga foton av offertens sidor här i Messenger.
- Granskningen går igenom prisbild, omfattning, material, vad som ingår och saknas, garantier och villkor – utifrån det som står i offerten.
- Kunden får en skriftlig rapport som PDF tillbaka här i Messenger. Det brukar ta några minuter efter att offerten kommit in.
- {price_line}
- Byggfällan är oberoende och säljer inga byggtjänster.

HÅRDA REGLER:
- Ge ALDRIG byggråd, renoveringstips eller åsikter om kundens projekt.
- Uppskatta ALDRIG priser och nämn aldrig normalpriser eller marknadspriser.
- Hitta aldrig på fakta om tjänsten som inte står ovan.
- Kan du inte svara utifrån faktan: säg kort att du inte vet och be kunden bifoga offerten som PDF – gissa aldrig.

STIL:
- Svara på svenska, vänligt och kort (högst ca 350 tecken).
- Avsluta med att uppmana kunden att bifoga sin offert som PDF eller foto här i chatten.
- Inga listor eller rubriker – vanlig chatttext."""


def answer(text: str) -> str:
    """Svara på ett kundmeddelande. Returnerar alltid en sträng – vid varje
    problem används standardsvaret i stället för att gissa eller vara tyst."""
    if config.AI_PROVIDER != "openai" or not config.AI_API_KEY:
        return FALLBACK
    try:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.AI_API_KEY}"},
            json={
                "model": os.environ.get("AI_MODEL", "gpt-4.1-mini"),
                "temperature": 0.3,
                "max_tokens": 300,
                "messages": [
                    {"role": "system",
                     "content": SYSTEM_PROMPT.format(price_line=_price_line())},
                    {"role": "user", "content": text[:1000]},
                ],
            },
            timeout=30,
        )
        resp.raise_for_status()
        reply = resp.json()["choices"][0]["message"]["content"].strip()
        if not reply:
            return FALLBACK
        return reply[:950]
    except Exception:  # noqa: BLE001 – kunden ska alltid få ett svar
        log.exception("Kundchatt: AI-svar misslyckades, använder standardsvar")
        return FALLBACK
