# Driftsättning – BYGGFÄLLAN AI (prototyp)
Skriven 2026-12-09. Priser kontrollerade via webbsökning 2026-12-09 – kolla aktuellt
pris hos leverantören innan köp. Inget är köpt eller abonnerat. Inga hemligheter
i kod eller i detta dokument – alla nycklar sätts som miljövariabler/secrets
hos hostingleverantören.

## Rekommenderat val: Fly.io (Frankfurt, `fra`)
Motivering:
- EU-region i Frankfurt (även Stockholm finns) – kunddata stannar i EU.
- Docker direkt från `Dockerfile` i detta repo – ingen omskrivning.
- HTTPS automatiskt (force_https i `fly.toml`), volym för `/app/data` så att
  jobb och PDF:er överlever omstarter.
- Billigast i drift för liten volym: shared-cpu-1x med 1 GB RAM ca $7,73/mån
  i Frankfurt (oktober 2026), plus volym ca $0,15/GB/mån. Personligt konto
  har $5 användningskredit/mån med kort registrerat.
- DPA finns på begäran hos Fly.io (GDPR) – begär och spara den innan produktion.
- Nackdel: amerikanskt bolag (som Render) – datan ligger i EU, men avtalet
  är med ett amerikanskt bolag. Dokumentera överföringen (SCC) i GDPR-dokumentet.

## Jämförelse

| | Fly.io | Render | Hetzner Cloud |
|---|---|---|---|
| Pris, liten app/mån | ca $7,73 (shared-cpu-1x, 1 GB, Frankfurt, okt 2026) | $7 (Starter, 0,5 CPU, 512 MB) + $6 för Postgres om den behövs | CX23 (tidigare CX22): €5,99/mån inkl. IPv4, 2 vCPU, 4 GB RAM, 40 GB NVMe (okt 2026) |
| EU-region | Frankfurt, Amsterdam, Paris, Stockholm m.fl. | Frankfurt (enda EU-regionen) | Falkenstein, Nürnberg (Tyskland), Helsingfors (Finland) |
| Bolag / jurisdiktion | USA | USA | Tyskland (EU-bolag) |
| GDPR / DPA | DPA på begäran (e-post till Fly.io) | DPA – verifiera aktuell DPA i Render-kontot innan produktion | DPA tecknas i Hetzner-kontot; tyskt bolag, EU-datacenter |
| HTTPS | Automatiskt | Automatiskt | Nej – sätt upp själv (t.ex. Caddy/Nginx + Let's Encrypt) |
| Deploy | `fly deploy` med Docker | Git eller Docker-image | Manuell server: installera Docker, kör containern själv |
| Databas | SQLite på volym räcker i prototypen; Managed Postgres från ca $38/mån vid behov | Postgres från $6/mån | Egen Postgres på samma server, eller hanterad databas |
| Cron (retention) | Fly Machines / schemalagd körning, eller anropa POST /admin/retention | Cron Jobs (betalas per sekund) | systemd-timer / cron på servern |
| Svårighetsgrad | Låg–medel | Lägst | Högst – du sköter OS, uppdateringar och SSL själv |
| Varning | Priserna varierar per region | Gratis Postgres upphör efter 30 dagar | Sedan juni 2026 är nya cloud-servrar begränsade för nya kunder – verifiera att beställning går igenom innan ni räknar med Hetzner |

Rekommendation: börja med **Fly.io Frankfurt**. Om Philip föredrar ett EU-bolag
och kan hantera en egen server är Hetzner billigast, men det kräver mer arbete
och beställningsbegränsningen måste kontrolleras först. Render är det enklaste
alternativet om Fly.io inte passar.

## Kostnad i drift (Fly.io, prototyp)
- App: ca $7,73/mån (ca 85 kr/mån, kursen varierar)
- Volym 5 GB: ca $0,75/mån
- Domän: ca 15 kr/mån
- OpenAI: ca 0,07 kr/offert (gpt-4.1-mini)
- Totalt prototypdrift: ca 100–200 kr/mån, i linje med docs-budget.md.

## Steg för steg – deploya på Fly.io
Kräver Philips godkännande och betalningsmetod hos Fly.io (kort på fil).
Inget av detta är gjort ännu.

1. Skapa konto på fly.io och installera `flyctl` lokalt
   (`curl -L https://fly.io/install.sh | sh`).
2. Logga in: `fly auth login`.
3. I `~/workspace/byggfallan/ai-prototype/`: `fly launch --no-deploy`
   (använd befintlig `fly.toml`, region `fra`).
4. Skapa volym: `fly volumes create byggfallan_data --region fra --size 5`.
5. Sätt hemligheter (aldrig i kod eller chat):
   ```bash
   fly secrets set VERIFY_TOKEN="$(openssl rand -hex 16)"
   fly secrets set APP_SECRET="$(openssl rand -hex 32)"
   fly secrets set PAGE_ACCESS_TOKEN="från Secure Vault – Meta-appen, se docs-meta-app.md"
   fly secrets set AI_PROVIDER="openai"
   fly secrets set AI_API_KEY="från Secure Vault – OpenAI, redan kopplad via custom.openai"
   fly secrets set RETENTION_DAYS="30"
   fly secrets set MAX_PDF_MB="10"
   fly secrets set MAX_PDF_PAGES="30"
   ```
   Obs: `AI_API_KEY` i prototypen läses från miljövariabeln. I produktion ska
   nyckeln hämtas via Secure Vault / leverantörens secret-hantering – lägg
   aldrig in en nyckel i git, i en fil eller i chatten.
6. Deploya: `fly deploy`.
7. Kontrollera: `curl https://byggfallan-ai.fly.dev/health` ska svara
   `{"ok": true, ...}`.
8. Koppla domän (t.ex. `byggfallan.se`): `fly certs add byggfallan.se`,
   peka DNS mot Fly.io enligt instruktionen, vänta på HTTPS-certifikat.
9. Sätt webhooken i Meta-appen till `https://byggfallan.se/messenger/webhook`
   (se docs-meta-app.md) och verifiera med `hub.verify_token`.

## Miljövariabler som behövs
| Variabel | Beskrivning | Hemlig? |
|---|---|---|
| VERIFY_TOKEN | Slumpmässig token som Meta skickar vid webhook-verifiering | Ja |
| APP_SECRET | Meta-appens App Secret (för signaturverifiering) | Ja |
| PAGE_ACCESS_TOKEN | Page Access Token för Byggfällan-sidan | Ja |
| AI_PROVIDER | `openai` (vald) eller `mock` (test) | Nej |
| AI_API_KEY | OpenAI API-nyckel | Ja |
| AI_MODEL | `gpt-4.1-mini` (standard) | Nej |
| RETENTION_DAYS | `30` | Nej |
| MAX_PDF_MB | `10` | Nej |
| MAX_PDF_PAGES | `30` | Nej |
| STORAGE_DIR | `/app/data` i containern | Nej |
| DATABASE_URL | `sqlite:////app/data/jobs.db` i containern | Nej |
| PAYMENTS_ENABLED | `false` – betalning är avstängd | Nej |

## Webhooken
- Verifiering: `GET /messenger/webhook?hub.mode=subscribe&hub.verify_token=<VERIFY_TOKEN>&hub.challenge=<challenge>` – svarar med challenge-texten.
- Meddelanden: `POST /messenger/webhook` – verifierar `X-Hub-Signature-256`
  med APP_SECRET, svarar 200 direkt, bearbetar sedan jobbet.
- Säker uppladdning: `GET/POST /ladda-upp/{token}` – signerad länk, 24 h, PDF max 10 MB.
- Admin: `GET /admin` (granskningskö), `GET /admin/job/{id}` (redigera),
  `POST /admin/review/{id}/approve|reject`, `POST /admin/retention`.

## Retention i drift
- Radering körs med `python -m app.retention` (i containern:
  `fly ssh console -C "python -m app.retention"`) eller via
  `POST /admin/retention`.
- Sätt upp schemalagd körning (dagligen): Fly.io Machines-körning, Render
  Cron Job eller systemd-timer på Hetzner.
- Loggen innehåller bara antal och jobb-id – aldrig personuppgifter.

## Kvarstående gap innan produktion
- Virusskanning (ClamAV) är inte installerad – filen läses bara som PDF,
  körs aldrig. Installera ClamAV i containern eller skanna vid intag.
- Adminsidan har ingen inloggning ännu – lägg bakom lösenord / VPN innan
  den exponeras publikt.
- Webhook-bearbetning är synkron i prototypen – vid volym behövs kö/worker.
- `delivery.send_file` skickar idag en lokal sökväg som fil-URL till
  Send API – i produktion måste rapporten laddas upp via Metas
  uppladdnings-API eller serveras via signerad HTTPS-länk.
- Databasen är SQLite på volym – räcker för prototyp, byt till Postgres
  vid större volym.
- Docker-bygget har inte körts i denna miljö (Docker saknas här) – kör
  `docker build -t byggfallan-ai:test .` lokalt eller låt Fly.io bygga vid
  första deployen, innan produktion.
