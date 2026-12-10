# BYGGFÄLLAN AI – Detaljerad kostnadsbudget
Uppskattningar 2026-12-09, i SEK om inget annat anges. Priser ändras – kolla aktuella priser hos leverantören innan köp. Inget är köpt eller abonnemang tecknat.

Växelkurs i beräkningarna: 1 USD ≈ 10,50 SEK (uppskattning, kolla aktuell kurs).

## AI – OpenAI API (vald leverantör)
Priser från sökta källor 2026-12-09: GPT-4o $2,50 per 1M input-token och $10 per 1M output-token, GPT-4o-mini $0,15 / $0,60, GPT-4.1 $2,00 / $8,00, GPT-4.1-mini $0,40 / $1,60.
OBS: GPT-4o är enligt OpenAI på väg att fasas ut 2027-01-14 – prototypen använder gpt-4.1-mini som standard.

Antagande per offert (5 sidor, ca 8 000 input-token, ca 2 000 output-token):
- gpt-4.1-mini: input 8 000 × $0,40/1M = $0,0032, output 2 000 × $1,60/1M = $0,0032 → ca $0,006 ≈ 0,07 kr/offert
- gpt-4o (jämförelse): ca $0,04 ≈ 0,42 kr/offert
- Två-offert-jämförelse: ca dubbelt, ca 0,15 kr (mini) / ca 0,85 kr (4o)

| Volym | AI-kostnad/mån (gpt-4.1-mini) | AI-kostnad/mån (gpt-4o) |
|---|---|---|
| 50 offerter/mån | ca 4 kr | ca 21 kr |
| 200 offerter/mån | ca 14 kr | ca 84 kr |
| 1 000 offerter/mån | ca 70 kr | ca 420 kr |

AI-kostnaden är liten i prototypen – den växer först vid stor volym eller vid bild/OCR-anrop.

## Hosting
| Post | Prototyp | Låg volym | Medel volym |
|---|---|---|---|
| VPS / app-hosting (t.ex. Fly.io / Render / Hetzner) | ca 100–200 kr/mån | ca 200–400 kr/mån | ca 400–800 kr/mån |
| Databas (Postgres, managed eller egen) | 0–100 kr/mån | ca 100–200 kr/mån | ca 200–400 kr/mån |
| Domän + SSL | ca 15 kr/mån | ca 15 kr/mån | ca 15 kr/mån |

## Lagring
- S3-kompatibel lagring, krypterad, auto-radering efter 30 dagar.
- 50 offerter/mån × ca 2 MB = 100 MB aktivt, försumbart. Kostnad ca 0–20 kr/mån i prototypen, ca 20–50 kr/mån vid 1 000 offerter/mån.

## OCR
- Prototypen: ingen extern OCR. Textextraktion lokalt (PyMuPDF, 0 kr).
- Inskannade PDF:er: lokal OCR (Tesseract, 0 kr, sämre kvalitet) eller extern OCR-tjänst vid behov – budgetera ca 0,10–0,50 kr/sida om extern OCR läggs till senare. Markera alltid OCR-text som osäker.

## Övriga tjänster
| Post | Kostnad |
|---|---|
| Meta-app / Messenger Platform | 0 kr |
| Virusskanning (ClamAV lokalt) | 0 kr |
| Övervakning / loggar | 0–100 kr/mån |
| E-post / notiser | 0–50 kr/mån |
| Betalning (Stripe, fas 3 – AVSTÄNGD) | 0 kr nu; transaktionsavgift senare, beslutas av Philip |

## Totalt, löpande
| Scenario | Totalt/mån (uppskattning) |
|---|---|
| Prototyp (test, få offerter) | ca 150–350 kr/mån |
| 50 offerter/mån | ca 300–700 kr/mån |
| 200 offerter/mån | ca 600–1 400 kr/mån |
| 1 000 offerter/mån | ca 1 000–2 500 kr/mån |

## Engångskostnader
- Byggtid prototyp: 1–2 veckor (arbete, ingen licenskostnad).
- Kunskapsbank 5–10 guider: innehållsarbete, kvalitetssäkring av Philip – ingen licenskostnad i prototypen.
- 300 guider (fas 3): innehållsarbete, ej prissatt här.

## Kostnad per offert (prototyp, gpt-4.1-mini)
Ca 0,07 kr AI + ca 2–5 kr hosting/lagring fördelat vid låg volym = ca 2–5 kr/offert vid 50/mån, sjunkande med volym.
