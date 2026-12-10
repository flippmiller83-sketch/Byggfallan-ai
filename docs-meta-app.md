# Meta-app – checklista för BYGGFÄLLAN AI
Skriven 2026-12-09. Allt här kräver Philips inloggning på Meta/Facebook –
inget av detta är gjort ännu, och inga hemligheter får stå i kod eller chatt.

## 0. Förutsättningar
- [ ] Facebook-konto med adminåtkomst till sidan **Byggfällan**
      (page_id `61597167161273`).
- [ ] Hosting uppe (se docs-drift.md) med publik HTTPS-URL,
      t.ex. `https://byggfallan.se` eller `https://byggfallan-ai.fly.dev`.
- [ ] `VERIFY_TOKEN` vald (slumpmässig sträng, sparad som secret hos hostingen). **Satt av Philip 2026-12-09: `[VERIFY_TOKEN – sätts som Fly-secret]` – sätt exakt detta som Fly-secret `VERIFY_TOKEN`.**

## 1. Skapa appen
- [ ] Gå till https://developers.facebook.com/ → "Mina appar" → "Skapa app".
- [ ] App-typ: **Annan / Företag** (Business) – välj den typ som passar
      en Messenger-integration för en företagssida.
- [ ] App-namn: `BYGGFÄLLAN AI` (eller `Byggfällan AI`).
- [ ] Koppla appen till ett Meta Business-konto om det efterfrågas.

## 2. Lägg till Messenger
- [ ] I appens dashboard: "Lägg till produkt" → **Messenger**.
- [ ] Gå till Messenger → Inställningar.

## 3. Webhook
- [ ] Callback-URL: `https://byggfallan-ai.fly.dev/messenger/webhook` (satt av Philip 2026-12-09)
      (eller den tillfälliga Fly.io-adressen tills domänen är kopplad).
- [ ] Verify token: samma värde som `VERIFY_TOKEN` hos hostingen.
- [ ] Klicka "Verifiera och spara" – Meta anropar
      `GET /messenger/webhook?hub.mode=subscribe&hub.verify_token=...&hub.challenge=...`
      och förväntar sig challenge-texten som svar. Misslyckas det: kontrollera
      att servern svarar på `/health` och att token stämmer exakt.
- [ ] Prenumerera på webhook-fält:
  - [ ] `messages` (inkommande meddelanden)
  - [ ] `messaging_postbacks` (knapptryckningar)

## 4. Koppla sidan
- [ ] I Messenger-inställningarna: "Lägg till eller ta bort sidor" →
      välj **Byggfällan** (page_id `61597167161273`).
- [ ] Generera **Page Access Token** för sidan.
- [ ] Spara token i Secure Vault / som secret hos hostingen
      (`PAGE_ACCESS_TOKEN`). Lägg den aldrig i kod, i en fil eller i chatten.
- [ ] Testa token: skicka ett testmeddelande till sidan och kontrollera
      att webhooken tar emot det (serverns logg / jobb i `/admin`).

## 5. Behörigheter
- [ ] `pages_messaging` – krävs för att ta emot och svara på meddelanden.
      Kräver appgranskning (App Review) för full åtkomst; i utvecklingsläge
      fungerar det bara för testpersoner kopplade till appen.
- [ ] `pages_read_engagement` – läs sidans inlägg/engagemang (om det behövs).
- [ ] Skicka in appen för granskning när flödet är testat, med beskrivning
      av vad BYGGFÄLLAN AI gör och en testanvändare / testvideo.

## 6. Business-verifiering
- [ ] Business-verifiering i Meta Business Suite kan krävas för vissa
      behörigheter – starta den tidigt, den kan ta tid.
- [ ] Verifiera företagsuppgifter för BYGGFÄLLAN enligt Metas instruktion.

## 7. Test innan live
- [ ] Testa med Philips eget konto: skicka en anonymiserad exempel-PDF
      via Messenger till sidan.
- [ ] Kontrollera att jobbet hamnar i `/admin`, att analysen ser rätt ut,
      att Philip kan redigera och godkänna, och att rapporten levereras.
- [ ] Testa säker uppladdning via `/ladda-upp/{token}`.
- [ ] Testa retention: `POST /admin/retention` med `--dry-run` först.
- [ ] Bekräfta att ingen rapport skickas utan godkännande.

## 8. När allt är grönt
- [ ] Sätt appen i **Live-läge** (från utvecklingsläge).
- [ ] Meddela på sidan att AI-granskning finns (inget löfte om priser
      eller garanterade besparingar).
- [ ] Betalning är AVSTÄNGD tills Philip godkänt leverantör, pris och flöde.

## Om något inte fungerar
- Webhook verifieras inte: kolla `VERIFY_TOKEN`, att servern är uppe,
  att HTTPS-certifikatet är giltigt, och att callback-URL:en är exakt rätt.
- Meddelanden kommer inte in: kolla att sidan är kopplad, att rätt
  webhook-fält är prenumererade, och att appen inte är i utvecklingsläge
  för en användare som inte är testperson.
- `pages_messaging` saknas: behörigheten måste godkännas i App Review.
