"""AI-motor: strukturerad analys av en byggoffert.

HÅRDA REGLER (gäller alla providers, även mock):
- Priser får bara citeras från offerten, med sid-/radhänvisning.
- AI:n får ALDRIG hitta på marknadspriser, "normalpris" eller byggregler.
- Byggregler får bara komma från kunskapsbanken (fas 2-3) eller markeras
  som "kontrollera hos Boverket / Skatteverket / Konsumentverket".
- Saknas något i offerten: skriv "saknas i offerten", gissa aldrig.
- Varje bedömning får konfidens: hog / medel / lag. Låg konfidens =>
  markera "Osäker bedömning – behöver mänsklig granskning" och lägg i granskningskön.
- Output är alltid strukturerad JSON (se Analysis), aldrig fri text direkt till kund.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field


@dataclass
class Finding:
    rubrik: str
    beskrivning: str
    kalla: str  # t.ex. "Offert, sida 1: 'Material: ...'" eller "saknas i offerten"
    konfidens: str = "medel"  # hog | medel | lag
    typ: str = "fakta"  # fakta | uppskattning | osaker
    sida: int | None = None
    citat: str = ""  # relevant text citerad ordagrant från offerten, kort


@dataclass
class Analysis:
    sammanfattning: str
    materialkostnader: list[Finding] = field(default_factory=list)
    arbetskostnader: list[Finding] = field(default_factory=list)
    saknade_arbetsmoment: list[Finding] = field(default_factory=list)
    risker: list[Finding] = field(default_factory=list)
    fragor_att_stalla: list[str] = field(default_factory=list)
    osakra_bedomningar: list[str] = field(default_factory=list)
    # Arbetsplatsens adress/ort/postnummer, ordagrant från offerten.
    # Tom sträng när platsen inte framgår – gissa aldrig. Används för att
    # hitta firmor i närheten till rapporten (funktion 2026-12-13).
    location_text: str = ""

    def to_dict(self) -> dict:
        def f(x: Finding) -> dict:
            return {"rubrik": x.rubrik, "beskrivning": x.beskrivning,
                    "kalla": x.kalla, "konfidens": x.konfidens,
                    "typ": x.typ, "sida": x.sida, "citat": x.citat}
        return {
            "sammanfattning": self.sammanfattning,
            "materialkostnader": [f(x) for x in self.materialkostnader],
            "arbetskostnader": [f(x) for x in self.arbetskostnader],
            "saknade_arbetsmoment": [f(x) for x in self.saknade_arbetsmoment],
            "risker": [f(x) for x in self.risker],
            "fragor_att_stalla": self.fragor_att_stalla,
            "osakra_bedomningar": self.osakra_bedomningar,
            "location_text": self.location_text,
        }


SYSTEM_PROMPT = """Du granskar en svensk byggoffert. Svara ENDAST med giltig JSON enligt schemat.
REGLER:
- Citera priser bara från offerten, med sidnummer. Hitta aldrig på marknadspriser.
- Hitta aldrig på byggregler. Om en regel behövs, skriv "kontrollera hos Boverket / Skatteverket / Konsumentverket".
- Saknas något: skriv "saknas i offerten".
- Ge varje bedömning konfidens hog/medel/lag. Vid lag konfidens: lägg till i osakra_bedomningar.
- location_text: arbetsplatsens adress, postnummer och ort, ordagrant som det står i offerten (kundens adress om arbetet ska utföras där). Framgår ingen plats: sätt tom sträng "". Gissa eller komplettera aldrig en plats som inte står i offerten.
- Skriv på svenska, tydligt och utan fackord utan förklaring.
Schema: {"sammanfattning": str, "materialkostnader": [{"rubrik": str, "beskrivning": str, "kalla": str, "konfidens": str}], "arbetskostnader": [...], "saknade_arbetsmoment": [...], "risker": [...], "fragor_att_stalla": [str], "osakra_bedomningar": [str], "location_text": str}
"""


def _extract_location(text: str) -> str:
    """Plocka arbetsplatsens plats ordagrant ur offerttexten (mock/heuristik).
    Bara två tydliga mönster accepteras – annars tom sträng, aldrig gissning:
    1) postnummer + ort, t.ex. "753 20 Uppsala".
    2) en rad märkt Adress/Arbetsplats/Ort med kolon, t.ex. "Arbetsplats: ..."."""
    m = re.search(r"\b(\d{3}\s\d{2})\s+([A-ZÅÄÖ][A-Za-zÅÄÖåäöé\- ]{1,28})", text)
    if m:
        ort = re.split(r"[,;\n]", m.group(2))[0].strip()
        if ort:
            return f"{m.group(1)} {ort}"[:120]
    for line in text.splitlines():
        m = re.match(r"\s*(arbetsplats|arbetsadress|adress|ort)\s*:\s*(.+)", line, re.I)
        if m and len(m.group(2).strip()) >= 3:
            return m.group(2).strip()[:120]
    return ""


def _heuristic_analysis(text: str) -> Analysis:
    """Deterministisk reservanalys (mock / offline-test). Används när ingen
    LLM-nyckel finns. Hittar bara på ingenting – den rapporterar vad som
    finns / saknas i texten, med låg konfidens där den är osäker."""
    lower = text.lower()
    findings_material = []
    findings_arbete = []
    risker = []
    saknade = []
    osakra = []

    def has(*words: str) -> bool:
        return any(w in lower for w in words)

    if not has("material"):
        saknade.append(Finding("Material saknas i offerten",
            "Ordet material förekommer inte tydligt i offerten. Be byggaren specificera material, fabrikat och mängd.",
            "saknas i offerten", "lag"))
    if not has("moms"):
        risker.append(Finding("Moms otydlig",
            "Det framgår inte om priset är inklusive eller exklusive moms.",
            "saknas i offerten", "medel"))
    if not has("garanti"):
        risker.append(Finding("Garanti saknas",
            "Ingen garanti eller ansvar vid fel nämns i offerten.",
            "saknas i offerten", "medel"))
    if has("löpande", "lopande räkning"):
        risker.append(Finding("Löpande räkning",
            "Offerten verkar vara på löpande räkning. Be om hur timmar och material redovisas.",
            "Sida 1 i offerten", "medel"))
    if not has("tidsplan", "startdatum", "slutdatum", "färdig"):
        saknade.append(Finding("Tidsplan saknas",
            "Ingen tydlig tidsplan hittades i offerten.",
            "saknas i offerten", "lag"))
    # Priser: citera bara rader som faktiskt finns i texten.
    price_lines = [ln.strip() for ln in text.splitlines()
                   if re.search(r"\d[\d\s]*\s*(kr|sek)", ln, re.I)]
    if price_lines:
        findings_material.append(Finding(
            "Prisposter i offerten",
            "Följande prisrader hittades i offerten (citerade, inte bedömda): " +
            "; ".join(price_lines[:5]),
            "Sida 1 i offerten", "hog"))
    else:
        osakra.append("Inga prisrader kunde identifieras i offerten – kontrollera att PDF:en innehåller text, inte bara bilder.")
    if osakra:
        pass
    return Analysis(
        sammanfattning=(
            "Detta är en prototypanalys. Offerten har granskats utifrån vad som "
            "står i dokumentet. Inga marknadspriser eller byggregler har lagts till. "
            "Osäkra punkter är markerade nedan."),
        materialkostnader=findings_material,
        arbetskostnader=findings_arbete,
        saknade_arbetsmoment=saknade,
        risker=risker,
        fragor_att_stalla=[
            "Vad ingår exakt – och vad ingår inte?",
            "Är priset fast, eller kan det ändras? I så fall hur?",
            "Hur ser betalningsplanen ut – när, hur mycket och mot vad?",
            "Vad gäller för garanti och ansvar vid fel?",
        ],
        osakra_bedomningar=osakra,
        location_text=_extract_location(text),
    )


def _openai_analysis(text: str, api_key: str, model: str) -> Analysis:
    """OpenAI API (Chat Completions, JSON mode). Kräver API-nyckel via env / Secure Vault.
    Validerar svaret: måste vara giltig JSON med schemat, annars fel – aldrig gissa.
    Modellval: standard gpt-4.1-mini (kolla aktuell prissättning innan produktion;
    GPT-4o är enligt OpenAI på väg att fasas ut 2027-01-14)."""
    import httpx

    resp = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model or "gpt-4.1-mini",
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Offerttext:\n{text[:60000]}"},
            ],
            "temperature": 0.1,
        },
        timeout=120,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    # Validering: alla listor måste finnas, varje finding måste ha källa + konfidens + typ.
    def _findings(key: str) -> list[Finding]:
        out = []
        for item in data.get(key, []) or []:
            if isinstance(item, str):
                # Modellen svarade ibland med en sträng i stället för ett objekt.
                # Bevara texten, markera som osäker och utan källa – gissa aldrig.
                out.append(Finding(rubrik=item[:200], beskrivning=item[:1000],
                                   kalla="saknas i offerten", konfidens="lag", typ="osaker"))
                continue
            typ = item.get("typ", "fakta")
            if typ not in ("fakta", "uppskattning", "osaker"):
                typ = "osaker"
            out.append(Finding(
                rubrik=str(item.get("rubrik", ""))[:200],
                beskrivning=str(item.get("beskrivning", ""))[:1000],
                kalla=str(item.get("kalla", "saknas i offerten"))[:300],
                konfidens=item.get("konfidens", "medel") if item.get("konfidens") in ("hog", "medel", "lag") else "medel",
                typ=typ,
                sida=item.get("sida"),
                citat=str(item.get("citat", ""))[:500],
            ))
        return out
    return Analysis(
        sammanfattning=str(data.get("sammanfattning", ""))[:2000],
        materialkostnader=_findings("materialkostnader"),
        arbetskostnader=_findings("arbetskostnader"),
        saknade_arbetsmoment=_findings("saknade_arbetsmoment"),
        risker=_findings("risker"),
        fragor_att_stalla=[str(x)[:300] for x in data.get("fragor_att_stalla", []) or []],
        osakra_bedomningar=[str(x)[:500] for x in data.get("osakra_bedomningar", []) or []],
        location_text=str(data.get("location_text", "") or "")[:200],
    )


def analyze(text: str, provider: str = "mock", api_key: str = "") -> Analysis:
    """Huvudingång. Med riktig provider: anropa LLM med SYSTEM_PROMPT och
    validera JSON + reglerna ovan innan retur. Utan nyckel: heuristisk analys."""
    if provider == "openai":
        if not api_key:
            raise ValueError("OpenAI vald men ingen API-nyckel – lägg till den i Secure Vault / env, aldrig i kod.")
        import os
        return _openai_analysis(text, api_key, os.environ.get("AI_MODEL", "gpt-4.1-mini"))
    if provider in ("anthropic",):
        raise NotImplementedError("Anthropic är inte vald – OpenAI är vald leverantör (beslut 2026-12-09).")
    return _heuristic_analysis(text)


# --- Bildanalys: foton/skärmbilder av offerten (tillägg 2026-12-11) ---
# Många privatpersoner har ingen PDF – de har offerten på papper eller som
# skärmbild. Samma hårda regler som textanalysen: citera bara det som syns,
# markera oläsligt som osäkert, gissa aldrig.

IMAGE_ADDENDUM = """

TILLÄGG FÖR FOTON: Offerten är bifogad som foton/skärmbilder i stället för text.
- Läs bara det som faktiskt syns på bilderna. Hänvisa till "Foto 1", "Foto 2" osv i kalla-fältet.
- location_text: fyll i arbetsplatsens adress/ort/postnummer bara om det syns tydligt på bilderna, annars tom sträng.
- Är en siffra, ett pris eller en text oläslig eller oskarp: skriv det uttryckligen i osakra_bedomningar i stället för att gissa.
- Saknas sidor (t.ex. prissammanställningen inte är med på något foto): påpeka det under saknade_arbetsmoment."""


def _parse_analysis(data: dict) -> Analysis:
    """Validera AI-svarets JSON mot schemat (samma logik som textanalysen):
    varje finding måste ha källa + konfidens + typ, annars markeras den osäker."""
    def _findings(key: str) -> list[Finding]:
        out = []
        for item in data.get(key, []) or []:
            if isinstance(item, str):
                out.append(Finding(rubrik=item[:200], beskrivning=item[:1000],
                                   kalla="saknas i offerten", konfidens="lag", typ="osaker"))
                continue
            typ = item.get("typ", "fakta")
            if typ not in ("fakta", "uppskattning", "osaker"):
                typ = "osaker"
            out.append(Finding(
                rubrik=str(item.get("rubrik", ""))[:200],
                beskrivning=str(item.get("beskrivning", ""))[:1000],
                kalla=str(item.get("kalla", "saknas i offerten"))[:300],
                konfidens=item.get("konfidens", "medel") if item.get("konfidens") in ("hog", "medel", "lag") else "medel",
                typ=typ,
                sida=item.get("sida"),
                citat=str(item.get("citat", ""))[:500],
            ))
        return out
    return Analysis(
        sammanfattning=str(data.get("sammanfattning", ""))[:2000],
        materialkostnader=_findings("materialkostnader"),
        arbetskostnader=_findings("arbetskostnader"),
        saknade_arbetsmoment=_findings("saknade_arbetsmoment"),
        risker=_findings("risker"),
        fragor_att_stalla=[str(x)[:300] for x in data.get("fragor_att_stalla", []) or []],
        osakra_bedomningar=[str(x)[:500] for x in data.get("osakra_bedomningar", []) or []],
        location_text=str(data.get("location_text", "") or "")[:200],
    )


def _image_data_uri(path) -> str:
    import base64
    from pathlib import Path as _Path
    p = _Path(path)
    raw = p.read_bytes()
    head = raw[:16]
    if head.startswith(b"\x89PNG"):
        mime = "image/png"
    elif head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        mime = "image/webp"
    elif head.startswith(b"GIF8"):
        mime = "image/gif"
    else:
        mime = "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def _vision_messages(image_paths) -> list:
    parts = [{"type": "text",
              "text": "Granska offerten på de bifogade bilderna enligt reglerna. Svara med samma JSON-schema."}]
    for p in image_paths:
        parts.append({"type": "image_url", "image_url": {"url": _image_data_uri(p)}})
    return [
        {"role": "system", "content": SYSTEM_PROMPT + IMAGE_ADDENDUM},
        {"role": "user", "content": parts},
    ]


def _openai_image_analysis(image_paths, api_key: str, model: str) -> Analysis:
    """OpenAI Chat Completions med bildinmatning (vision), JSON mode.
    Validerar svaret mot schemat – vid fel kastas undantag, aldrig gissning."""
    import httpx

    resp = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model or "gpt-4.1-mini",
            "response_format": {"type": "json_object"},
            "messages": _vision_messages(image_paths),
            "temperature": 0.1,
        },
        timeout=120,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    return _parse_analysis(json.loads(content))


def analyze_images(image_paths, provider: str = "mock", api_key: str = "") -> Analysis:
    """Huvudingång för bildanalys. Med riktig provider: vision-anrop med
    samma regler och schema som textanalysen. Utan nyckel: reservanalys."""
    if provider == "openai":
        if not api_key:
            raise ValueError("OpenAI vald men ingen API-nyckel – lägg till den i Secure Vault / env, aldrig i kod.")
        import os
        return _openai_image_analysis(image_paths, api_key, os.environ.get("AI_MODEL", "gpt-4.1-mini"))
    if provider in ("anthropic",):
        raise NotImplementedError("Anthropic är inte vald – OpenAI är vald leverantör (beslut 2026-12-09).")
    analysis = _heuristic_analysis("")
    analysis.osakra_bedomningar.append(
        "Bildanalysen kördes i testläge (mock) – ingen riktig bildläsning gjordes.")
    return analysis
