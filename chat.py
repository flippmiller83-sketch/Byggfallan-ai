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
import re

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

# Firmor i närheten direkt i chatten (2026-12-13): kunden frågar om firmor
# eller uppger en plats här i konversationen. Uppslagningen sker ALLTID i kod
# via places.find_firms – AI:n namnger aldrig firmor själv. Detekteringen
# nedan är därför deterministisk (regex/nyckelord, ingen AI).
LOCATION_ASK = (
    "Visst! Vilken ort eller vilket postnummer gäller det? Skriv platsen här, "
    "så slår jag upp tre byggfirmor i närheten åt dig."
)
FIRMS_INTRO = "Här är byggfirmor i närheten av {plats}:"
FIRMS_NONE = (
    "Jag hittade tyvärr inga byggfirmor i närheten av {plats} i registret jag "
    "söker i just nu. Det betyder inte att det saknas firmor där – skicka "
    "gärna in din offert som PDF eller foto här i chatten, så granskar jag "
    "den åt dig."
)
FIRMS_DISCLAIMER = (
    "Byggfällan är oberoende och rekommenderar ingen specifik firma – "
    "listan är bara en praktisk hjälp för att hämta in mot-offerter."
)
FIRMS_CTA = (
    "Skicka gärna in din offert här i chatten, så granskar jag den. "
    "Får du in en offert till kan jag dessutom jämföra dem åt dig."
)

_POSTNR_RE = re.compile(r"\b(\d{3})\s?(\d{2})\b")
_TOWN = r"([A-ZÅÄÖ][a-zåäöé]{1,}(?:-[A-Za-zÅÄÖåäöé]+)?)"
_PLACE_PATTERNS = [
    re.compile(r"(?:bor i|nära|kring|runt|i närheten av)\s+" + _TOWN,
               re.IGNORECASE),
    # Fristående "i X" kräver stor begynnelsebokstav för att inte träffa
    # varje "i ..." i vanlig text.
    re.compile(r"\bi\s+" + _TOWN),
    # Ort sist i meddelandet efter skiljetecken, t.ex.
    # "...i min närhet! Veberöd" – vanligt när kunden skriver platsen
    # som ett tillägg i samma meddelande.
    re.compile(r"[!,.]\s*" + _TOWN + r"\s*$"),
]
_FIRM_WORDS = ("företag", "firma", "firmor", "hantverkare", "byggare",
               "snickare", "entreprenad", "entreprenör")
_FIRM_HINTS = ("närheten", "närhet", "nära", "närmast", "finns", "vilka", "vilken",
               "tips", "hitta", "kolla", "rekommender", "lokala", "kring", "runt",
               "bor")
# Vanliga chattord som aldrig är en plats – skydd mot att ett kort svar på
# platsfrågan (t.ex. "Tack!") misstolkas som ort. Pronomen/possessiv här
# skyddar också platsmönstren ("nära mig" är ingen ort).
_NOT_A_PLACE = {
    "tack", "hej", "hallå", "okej", "ok", "bra", "gärna", "visst",
    "absolut", "perfekt", "toppen", "super", "fint", "härligt", "klart",
    "javisst", "nej", "ja",
    "mig", "dig", "oss", "sig", "här", "där", "mitt", "vårt", "hem",
    "hemma",
}
_QUESTION_STARTERS = ("vad", "hur", "kan", "varför", "när", "vem",
                      "vilken", "vilka", "finns", "kostar")


def extract_location(text: str) -> str | None:
    """Plocka ut en plats (postnummer och/eller ort) ur ett chattmeddelande.
    Returnerar platsen som söksträng eller None. Deterministisk – ingen AI,
    och inget gissas fram: bara uttryckliga platser i texten matchas."""
    if not text:
        return None
    t = " ".join(text.strip().split())
    m = _POSTNR_RE.search(t)
    if m:
        postnr = f"{m.group(1)} {m.group(2)}"
        # Ortnamn direkt efter postnumret, t.ex. "753 20 Uppsala".
        rest = t[m.end():].strip(" ,.!?")
        town = re.match(_TOWN, rest)
        return f"{postnr} {town.group(1)}".strip() if town else postnr
    for pattern in _PLACE_PATTERNS:
        m = pattern.search(t)
        if m:
            place = m.group(1).strip(" ,.!?")
            if len(place) >= 2 and place.lower() not in _NOT_A_PLACE:
                return place
    return None


def asks_for_firms(text: str) -> bool:
    """Frågar meddelandet om byggfirmor i närheten? Deterministisk
    nyckelordsmatchning – kräver både ett firm-ord och en närhets-/frågevink."""
    if not text:
        return False
    t = text.lower()
    if not any(w in t for w in _FIRM_WORDS):
        return False
    return any(w in t for w in _FIRM_HINTS) or "?" in t


def looks_like_location_answer(text: str) -> bool:
    """Ser meddelandet ut som ett kort svar på platsfrågan, t.ex. bara
    "Uppsala"? Används bara när en platsfråga faktiskt väntar – och aldrig
    för ja/nej, frågor om tjänsten eller vanliga chattord."""
    if not text or "?" in text:
        return False
    t = " ".join(text.strip().split()).strip(" .!").lower()
    if not t or t in _NOT_A_PLACE:
        return False
    words = t.split()
    if len(words) > 4 or words[0] in _QUESTION_STARTERS:
        return False
    return all(re.fullmatch(r"[a-zåäöé\-]+", w) and len(w) >= 3
               for w in words)


def format_firms_reply(location_text: str, firms: list[dict]) -> str:
    """Formatera firmorna från places.find_firms till ett chattmeddelande.
    Bara uppgifter som faktiskt finns tas med – inget fylls i eller gissas.
    Tom lista ger ett ärligt svar utan påhittade firmor."""
    if not firms:
        return FIRMS_NONE.format(plats=location_text)
    lines = [FIRMS_INTRO.format(plats=location_text), ""]
    for i, firm in enumerate(firms, start=1):
        lines.append(f"{i}. {firm['namn']}")
        if firm.get("betyg"):
            betyg = f"{firm['betyg']:.1f}".replace(".", ",")
            lines.append(f"   Betyg: {betyg} av 5")
        if firm.get("telefon"):
            lines.append(f"   Tel: {firm['telefon']}")
        if firm.get("webbplats"):
            lines.append(f"   Webb: {firm['webbplats']}")
        if firm.get("adress"):
            lines.append(f"   Adress: {firm['adress']}")
        lines.append("")
    lines.append(FIRMS_DISCLAIMER)
    lines.append(FIRMS_CTA)
    return "\n".join(lines)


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
- Kunden kan också få firmor direkt här i chatten: skriver kunden sin ort eller sitt postnummer slår systemet upp tre bygg- och renoveringsfirmor i närheten och visar dem i konversationen. Uppslagningen görs av systemet, aldrig av dig.
- {price_line}
- Byggfällan är oberoende och säljer inga byggtjänster.

HÅRDA REGLER:
- Ge ALDRIG byggråd, renoveringstips eller åsikter om kundens projekt.
- Uppskatta ALDRIG priser och nämn aldrig normalpriser eller marknadspriser.
- Namnge ALDRIG specifika företag eller firmor själv – firmor i närheten slås alltid upp av systemet separat. Frågar kunden efter firmor: be kunden skriva sin ort eller sitt postnummer här i chatten.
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
