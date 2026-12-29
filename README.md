# DHL-bilar

Databas över fordon med DHL-logga, oavsett ägare. **Repot måste vara privat**, annars körs inte automatiken.

- **Lägg till bilar:** Issues → New issue → Ny DHL-bil. Bilarna sparas och ärendet stängs automatiskt.
- **Lägg till en lista:** ladda upp en CSV-fil i `import/`. Kolumnerna finns i `import/MALL.csv.txt`. Rader med fel hamnar i en `.fel.txt`-fil.
- **Se bilarna:** `OVERSIKT.md`, `fordon.csv` eller SQLite-filen `dhl.db`.
- **Lokalt formulär:** `python3 dhl.py webb`. Hämta och skicka ändringar med git före och efter.
- **Förfrågningar** till Transportstyrelsen och DHL: `forfragningar.txt`.

Spara inga uppgifter om förare eller privatpersoner.
