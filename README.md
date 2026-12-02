# Mein Tag – Mittagsmenüs & ÖV

Web-App fürs Handy:
* **Menüs**: Berit Speicher (Wochenmenü-PDF inkl. Wochenhit) und Gemsli Teufen (Menübild, per Texterkennung) für die laufende Woche
* **ÖV**: Live-Abfahrten ab St. Gallen, Guggeien (transport.opendata.ch)

## So funktioniert es
GitHub Actions liest die Menüs werktags morgens und vormittags sowie sonntags automatisch aus
(`scraper/build_data.py` → `site/data/menus.json`) und veröffentlicht den Ordner `site/` auf GitHub Pages.
Die ÖV-Abfahrten lädt die App direkt live beim Öffnen.

## Einrichten (einmalig)
1. Neues **öffentliches** Repository auf GitHub anlegen und alle Dateien hochladen.
2. Im Repository: **Settings → Pages → Build and deployment → Source: „GitHub Actions“**.
3. **Actions**-Tab → Workflow „Menüs aktualisieren & veröffentlichen“ → **Run workflow**.
4. Nach ca. 2 Minuten ist die App unter `https://<benutzername>.github.io/<repository>/` erreichbar.
5. Auf dem Android-Handy in Chrome öffnen → Menü ⋮ → **„Zum Startbildschirm hinzufügen“ / „App installieren“**.

## Anpassen
* ÖV-Haltestelle: `OEV_STATION` in `site/index.html` (ID über https://transport.opendata.ch/v1/locations?query=…)
* Weitere Menü-Anbieter: Funktion in `scraper/menu_web.py` schreiben und in `QUELLEN` eintragen
* Weitere Module (z. B. Licht): Eintrag in `MODULE` in `site/index.html`

## Lokal testen
```
pip install -r requirements.txt     # zusätzlich: tesseract-ocr + tesseract-ocr-deu
python scraper/build_data.py
python -m http.server -d site 8000  # → http://localhost:8000
```
`scraper/menu_web.py` und `scraper/berit_menu.py` funktionieren weiterhin auch eigenständig (lokaler Server bzw. Kommandozeile).
