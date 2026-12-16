# Feed quotazioni giornaliero

Questa cartella aggiorna ogni giorno lavorativo `quotes.json` con l'ultimo NAV dei due fondi del portafoglio.
La dashboard (`index.html`) legge quel file: niente scraping dal browser, niente problemi di CORS.

| Fondo | ISIN | Fonte |
|---|---|---|
| JPMorgan Target Obbligazionario 2031 A EUR Dis | IE0003XHPXV5 | pagina del fondo su FondiOnline.it |
| Schroder ISF Global Convertible Bond B EUR Hedged Dis | LU0587553974 | pagina del fondo su finanzen.net |

## Attivazione (circa 5 minuti)

1. Crea un repository GitHub **pubblico** e caricaci il contenuto di questa cartella
   (`update_quotes.py`, `quotes.json`, `.github/workflows/update-quotes.yml`).
   Contiene solo NAV pubblici: nessun dato personale.
2. Nel repository: **Settings → Actions → General → Workflow permissions → Read and write permissions**.
3. Scheda **Actions → Aggiorna quotazioni → Run workflow** per provarlo subito. Deve diventare verde e aggiornare `quotes.json`.
4. Nella dashboard, in fondo alla pagina, incolla
   `https://raw.githubusercontent.com/<utente>/<repo>/main/quotes.json` e premi **Salva feed**.
5. Tieni `index.html` sul tuo computer: contiene quote e importi del portafoglio, non va pubblicato online.

Da quel momento il job gira alle 06:40 e alle 17:40 UTC nei giorni feriali.

## Cosa succede se una fonte cambia

- Lo script scarta valori non plausibili (variazione oltre il 15%, data vecchia o futura, ISIN assente nella pagina).
- In quel caso il vecchio NAV resta nel file, il job diventa rosso e GitHub ti manda un'email.
- La dashboard, intanto, segnala "Quotazione datata" sulla scheda del fondo dopo 5 giorni senza aggiornamenti.
- Il NAV si può sempre inserire a mano con **Aggiorna Prezzo / NAV**.

## Modifiche

- Nuovo fondo o nuova pagina: aggiorna `INSTRUMENTS` in `update_quotes.py` (ISIN e URL della pagina del fondo) e il campo
  "URL pagina quotazione" in **Modifica / ISIN** nella dashboard.
- Prova dei parser senza rete: `python update_quotes.py --selftest`.
- Lo script fa una richiesta al giorno per pagina. Controlla i termini d'uso dei siti prima di aumentare la frequenza.
