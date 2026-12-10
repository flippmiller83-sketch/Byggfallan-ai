# GDPR, personuppgiftsbiträdesavtal (DPA) och underleverantörer
Uppdaterad 2026-12-09. Detta är en redovisning, inte juridisk rådgivning.
Inget produktionssystem med riktiga kunduppgifter innan säkerhet och dataskydd är genomgångna.

## Beslut från Philip (2026-12-09)
- AI-leverantör: OpenAI API.
- Alla rapporter granskas och godkänns manuellt av Philip innan leverans.
- Kunders PDF-filer sparas maximalt 30 dagar och raderas automatiskt.
- Betalningsfunktionen är avstängd.
- Börja med 5–10 kvalitetssäkrade guider.

## Personuppgiftsansvar
- BYGGFÄLLAN (Philip) är personuppgiftsansvarig för kundens offert och kontaktuppgifter.
- Underleverantörer nedan är personuppgiftsbiträden – de får bara behandla data på BYGGFÄLLANs instruktioner.

## Underleverantörer
| Underleverantör | Vad de gör | Data | DPA / avtal | Dataskydd |
|---|---|---|---|---|
| Meta (Facebook / Messenger) | Tar emot meddelanden och bilagor | Meddelandetext, PDF-bilaga, PSID | Metas villkor för Pages + Messenger Platform | Data lämnar EU enligt Metas villkor – kolla aktuella villkor innan produktion |
| OpenAI (API) | AI-analys av offerttext | Offerttext (namn/adress i offerten om kunden inte anonymiserat) | DPA finns, uppdaterad 2025-12-01, ikraft 2026-01-01, inkorporerad i OpenAI Services Agreement. Avtalsenhet för EES: OpenAI Ireland Ltd. | API-data används inte för träning som standard sedan 2023-03-01, om kunden inte uttryckligen samtycker. Abuse-monitoring-loggar sparas upp till 30 dagar som standard. EU-residens är inte standard – det är en inställning per projekt för berättigade organisationer, och kan kräva försäljningskontakt. Överföring: SCC (modul 2 och 3) + UK Addendum. |
| Hosting (ej vald än) | Server, databas, lagring | Jobbmetadata, PDF:er (krypterade), rapporter | DPA måste tecknas med vald leverantör innan produktion | Välj EU-hosting där det går |
| OCR | Ingen extern OCR i prototypen – textextraktion sker lokalt (PyMuPDF). Inskannade PDF:er markeras, OCR som reserv är lokal (Tesseract) om den läggs till | – | – | – |

Källor för OpenAI-uppgifterna (sökta 2026-12-09): OpenAI DPA, GDPR & AI Act compliance review – "API and ChatGPT business products: contractually no training by default since 2023-03-01" och "Default API processing is not EU-resident; EU residency is available to eligible organisations, set per project". DPA: "OpenAI's Data Processing Addendum, updated 1 December 2025 and effective 1 January 2026, supplements, and is incorporated into, the OpenAI Services Agreement". Subprocessorer: OpenAI listar 16 tredjeparts-underleverantörer (kontrollerat 2026-10-16) – kolla aktuell lista på openai.com innan produktion.

## Vad som måste vara klart innan produktion
- [] DPA tecknat / accepterat med OpenAI (via API-avtalet) – verifiera att det gäller ert konto.
- [] EU-residens för OpenAI-projektet aktiverat om det är tillgängligt för ert konto, annars dokumentera överföringen (SCC).
- [] Zero Data Retention (ZDR) ansökt om datakänsligheten motiverar det – kräver godkännande från OpenAI.
- [] Hosting-leverantör vald (EU), DPA tecknat.
- [] Integritetspolicy + villkor publicerade, med retention 30 dagar, syfte, rättigheter (radering, tillgång, invändning).
- [] Anonymisering: be kunden ta bort personnummer / känsliga uppgifter innan uppladdning, eller anonymisera automatiskt i intaget.
- [] Raderingsrutin testad: PDF + extraherad text + rapport raderas automatiskt efter 30 dagar (implementerad i `app/retention.py`, testad 2026-12-09 – gammalt jobb raderades, nytt lämnades orört; schemalägg daglig körning i drift).
- [] Loggar innehåller aldrig namn, adress, personnummer eller priser.
- [] Ingen träning av modeller på kunddata – verifiera inställningen i OpenAI-kontot.
- [] DPIA (konsekvensbedömning) om känsliga uppgifter kan förekomma – rekommenderas.

## Retention i prototypen
- PDF:er: max 30 dagar, sedan auto-radering (beslut 2026-12-09).
- Rapporter: sparas separat, max 90 dagar om kunden godkänt – annars 30 dagar.
- OpenAI abuse-loggar: upp till 30 dagar som standard (OpenAI).
