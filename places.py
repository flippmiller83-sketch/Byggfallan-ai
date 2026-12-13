"""Firmor i närheten – uppslagning för granskningsrapporten (2026-12-13).

HÅRDA REGLER:
- Hitta ALDRIG på firmor, betyg, telefonnummer eller adresser. Bara uppgifter
  som faktiskt kommer tillbaka från källan får användas.
- Hittas färre än tre firmor: returnera dem som finns. Hittas inga: tom lista
  (rapporten utelämnar då sektionen helt).
- Fel eller timeout får ALDRIG stoppa rapporten – den här modulen kastar
  aldrig undantag vidare, den loggar och returnerar tom lista.

Källor (utbytbara):
- Med PLACES_API_KEY i miljön: Google Places API (New) – ger även betyg.
- Annars: OpenStreetMap – Nominatim för geokodning av platsen och Overpass
  API för firmor (craft/office-taggar). Gratis, ingen nyckel, men inga betyg
  och glesare täckning än Google.
"""
from __future__ import annotations

import logging

import httpx

import config

log = logging.getLogger("byggfallan.places")

USER_AGENT = "Byggfallan-AI/1.0 (offertgranskning; firmor i närheten)"
RADIUS_M = 12000


def _clean(firm: dict) -> dict | None:
    """Behåll bara fält som faktiskt finns. En firma utan namn är värdelös."""
    name = str(firm.get("namn", "") or "").strip()
    if not name:
        return None
    out = {"namn": name[:120]}
    for key in ("adress", "telefon", "webbplats"):
        val = str(firm.get(key, "") or "").strip()
        if val:
            out[key] = val[:200]
    rating = firm.get("betyg")
    if isinstance(rating, (int, float)) and 0 < rating <= 5:
        out["betyg"] = float(rating)
    return out


def _google_places(location_text: str, limit: int) -> list[dict]:
    """Google Places API (New), textsökning 'byggfirma renovering <plats>'."""
    resp = httpx.post(
        "https://places.googleapis.com/v1/places:searchText",
        headers={
            "X-Goog-Api-Key": config.PLACES_API_KEY,
            "X-Goog-FieldMask": (
                "places.displayName,places.formattedAddress,"
                "places.nationalPhoneNumber,places.websiteUri,places.rating"
            ),
        },
        json={
            "textQuery": f"byggfirma renovering {location_text}",
            "languageCode": "sv",
            "regionCode": "SE",
            "maxResultCount": 10,
        },
        timeout=15,
    )
    resp.raise_for_status()
    firms = []
    for place in resp.json().get("places", []) or []:
        firms.append({
            "namn": (place.get("displayName") or {}).get("text", ""),
            "adress": place.get("formattedAddress", ""),
            "telefon": place.get("nationalPhoneNumber", ""),
            "webbplats": place.get("websiteUri", ""),
            "betyg": place.get("rating"),
        })
    return firms[:limit]


def _geocode(location_text: str) -> tuple[float, float] | None:
    """Ort/postnummer -> (lat, lon) via Nominatim. None om platsen inte hittas."""
    resp = httpx.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": location_text, "format": "jsonv2", "limit": 1,
                "countrycodes": "se"},
        headers={"User-Agent": USER_AGENT},
        timeout=15,
    )
    resp.raise_for_status()
    hits = resp.json()
    if not hits:
        return None
    return float(hits[0]["lat"]), float(hits[0]["lon"])


def _overpass(location_text: str, limit: int) -> list[dict]:
    """OpenStreetMap Overpass: hantverkare/byggfirmor runt platsen."""
    coords = _geocode(location_text)
    if coords is None:
        log.info("Places: platsen %r kunde inte geokodas", location_text)
        return []
    lat, lon = coords
    query = f"""
    [out:json][timeout:20];
    (
      nwr["craft"~"builder|carpenter|plumber|electrician|painter|roofer|tiler|hvac|glazier"](around:{RADIUS_M},{lat},{lon});
      nwr["office"="construction_company"](around:{RADIUS_M},{lat},{lon});
    );
    out center tags 40;
    """
    resp = httpx.post(
        "https://overpass-api.de/api/interpreter",
        data={"data": query},
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    resp.raise_for_status()
    firms, seen = [], set()
    for el in resp.json().get("elements", []) or []:
        tags = el.get("tags", {}) or {}
        name = (tags.get("name") or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        street = " ".join(x for x in [tags.get("addr:street", ""),
                                      tags.get("addr:housenumber", "")] if x)
        city = tags.get("addr:city", "")
        adress = ", ".join(x for x in [street, city] if x)
        firms.append({
            "namn": name,
            "adress": adress,
            "telefon": tags.get("contact:phone") or tags.get("phone") or "",
            "webbplats": tags.get("contact:website") or tags.get("website") or "",
        })
    # Firmor med kontaktuppgifter är mest användbara för kunden – de först.
    firms.sort(key=lambda f: 0 if (f["telefon"] or f["webbplats"]) else 1)
    return firms[:limit]


def find_firms(location_text: str, limit: int = 3) -> list[dict]:
    """Slå upp upp till `limit` bygg-/renoveringsfirmor nära platsen.
    Returnerar alltid en lista (tom vid problem) – kastar aldrig undantag."""
    location_text = (location_text or "").strip()
    if not location_text:
        return []
    try:
        if config.PLACES_API_KEY:
            raw = _google_places(location_text, limit)
            source = "Google Places"
        else:
            raw = _overpass(location_text, limit)
            source = "OpenStreetMap"
    except Exception:  # noqa: BLE001 – uppslagning får aldrig stoppa rapporten
        log.exception("Places: uppslagning misslyckades för %r", location_text)
        return []
    firms = [f for f in (_clean(x) for x in raw) if f]
    log.info("Places: %d firmor via %s för %r", len(firms), source, location_text)
    return firms[:limit]
