# Säker uppladdning via separat länk – undersökning
Undersökt 2026-12-09.

## Problemet med direktbilaga i Messenger
- Bilagslänkar från Meta upphör att gälla – de måste laddas ner direkt när de kommer in.
- Messenger har storleksgränser (Meta dokumenterar 25 MB för flera mediatyper; gränsen för filer varierar per plattform).
- Kunden har ingen bekräftelse på att filen kom fram i läsbart skick, och ingen möjlighet att ladda upp igen med samma länk.

## Alternativ: separat uppladdningslänk
Kunden får en unik länk i Messenger, t.ex. `https://byggfallan.se/ladda-upp/<token>`:
- Token är signerad (HMAC), giltig 24 timmar, kopplad till ett ärende (job_id).
- Bara PDF, max 10 MB, virusskanning vid uppladdning.
- Sidan visar: vad som laddas upp, hur länge filen sparas (30 dagar), och att den raderas automatiskt.
- Efter uppladdning: bekräftelse i Messenger, sedan samma flöde som direktbilaga.

## Fördelar / nackdelar
| | Direktbilaga i Messenger | Separat länk |
|---|---|---|
| Enkelhet för kunden | Högst – skicka som vanligt | Ett klick extra, men tydligare |
| Stora filer | Begränsat | Bättre, kontrollerad gräns |
| Säkerhet | Meta-länk, upphör att gälla | Egen token, 24 h, loggning |
| Spårbarhet | Sämre | Bättre – ärende + token |
| Fungerar utan Facebook-inloggning | Nej | Ja, med token |

## Rekommendation
Erbjud båda: direktbilaga för enkla fall, separat länk som standard i Messenger-flödet ("Vill du ladda upp via säker länk istället?"). Prototypen implementerar länken i `app/upload.py` (HMAC-token, 24 h).
