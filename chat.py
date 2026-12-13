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

# Två-offert-jämförelse (2026-12-13): kunden har redan en granskad offert och
# skickar in en till. Frågan ställs med snabbvalsknappar (payloads nedan).
COMPARE_QUESTION = (
    "Jag ser att du redan har en granskad offert hos oss. Vill du jämföra den "
    "här offerten med din förra? Då ställer jag dem sida vid sida – pris, "
    "omfattning, material och garantier – i en egen jämförelserapport."
)
COMPARE_YES = "COMPARE_YES"
COMPARE_NO = "COMPARE_NO"
COMPARE_NO_REPLY = (
    "Okej, då behåller vi de två granskningarna var för sig. Vill du jämföra "
    "dem senare är det bara att skriva till oss här i chatten."
)
COMPARE_INTRO = "Här kommer jämförelsen av dina två offerter."
COMPARE_GONE = (
    "Jag kunde tyvärr inte hitta båda offerterna längre, så det blev ingen "
    "jämförelse den här gången. Skicka gärna in dem igen om du vill jämföra."
)
COMPARE_FAILED = (
    "Något gick fel när jämförelsen skulle göras. Dina två granskningar finns "
    "kvar var för sig – en människa tittar på ärendet."
)
COMPARE_STALE = (
    "Den jämförelsen är inte aktuell längre. Skicka in en ny offert så frågar "
    "jag igen om du vill jämföra."
)

# Firmor i närheten (2026-12-13): skickas efter rapporten när offerten saknade
# plats, så att kunden vet hur lokala firmor kan komma med nästa gång.
LOCATION_HINT = (
    "En sak till: i den här offerten hittade jag ingen arbetsplats eller ort, "
    "så rapporten innehåller inga lokala firmor. Står din ort i nästa offert "
    "lägger jag med tre firmor i din närhet som du kan begära mot-offerter från."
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
- Kunden kan jämföra två offerter: den som redan har en granskad offert och skickar in en till får frågan om de två ska jämföras. Säger kunden ja får den en jämförelserapport som PDF som jämför pris, omfattning, material, garantier och vad som saknas i vardera offerten.
- Om offerten innehåller en adress eller ort finns i rapporten även tre bygg- och renoveringsfirmor i kundens närhet som kunden kan begära mot-offerter från. Byggfällan är oberoende och rekommenderar ingen specifik firma.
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
