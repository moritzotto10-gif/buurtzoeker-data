# Buurtzoeker: nachtelijke activiteiten

Elke nacht worden de activiteiten van Versa Welzijn (Huizen) en Haven 5 ingelezen en samengevoegd tot
`data/activiteiten_samen.json`. Dat bestand is de bron voor de buurtzoeker. In `data/status.json` staat hoeveel
activiteiten elke bron gaf en of er iets mis was.

## Opzetten (eenmalig, ongeveer 15 minuten)
1. Maak op github.com een nieuwe repository, bijvoorbeeld `buurtzoeker-data`. Dit bestand bevat alleen openbare
   activiteiten, geen persoonsgegevens, dus *Public* mag. Zet Burenverbinders en buurtbiebs **niet** in deze repository.
2. Kies **Add file, Upload files** en sleep de mappen `scripts` en `data` en de bestanden `README.md` en `.gitignore`
   erin (`.gitignore` is onzichtbaar in Finder: druk op Cmd+Shift+.). Kies **Commit changes**.
3. Maak de werkstroom aan: **Add file, Create new file**, typ als naam `.github/workflows/nachtelijk.yml`
   en plak de inhoud van `github-workflow/nachtelijk.yml` erin. Kies **Commit changes**.
4. Ga naar **Settings, Actions, General, Workflow permissions** en kies **Read and write permissions**. Opslaan.
5. Ga naar het tabblad **Actions**, kies **Activiteiten bijwerken** en klik op **Run workflow**. Na ongeveer 12 minuten
   staat er een groen vinkje en bestaat `data/activiteiten_samen.json`.

## Fouten
- Bij een mislukte run stuurt GitHub een mail aan de eigenaar van de repository. Open dan de run in het tabblad
  Actions en kijk welke stap rood is.
- Geeft een bron vannacht niets (of minder dan de helft van de vorige keer), dan blijven de oude gegevens van die bron
  staan en staat de reden in `data/status.json`.
- Meestal betekent dit dat de bronwebsite is veranderd. Pas dan het bijbehorende script in `scripts/` aan.

## Lokaal testen
`python3 scripts/scrape_versa.py && python3 scripts/scrape_haven5.py && python3 scripts/samenvoegen.py`
