# Assistant

Persönliche Web-App fürs Handy (St. Gallen, Guggeien):

| Reiter | Inhalt | Quelle |
|---|---|---|
| **Heute** | Datum + Wetter, nächste 2 Busse, Wochenhit + Mittagsmenüs, neueste Mitteilungen, nächste Abfuhr | alle unten |
| **Home** | Fernseher (Plex starten, ausschalten), PC-Status und Raumklima aus Home Assistant auf dem Raspberry Pi – unterwegs über Tailscale; Adresse und Token nur auf dem Handy gespeichert | Home Assistant (eigener Pi) |
| **Menüs** | Wochenmenüs Berit Speicher (PDF, inkl. Wochenhit) und Gemsli Teufen (Menübild, Texterkennung) | von GitHub vorab ausgelesen |
| **ÖV** | Abfahrten Guggeien, „Nach Hause“ (inkl. schnellste Route und Ausweichziel Neudorf), Haltestelle wechseln, Karte | transport.opendata.ch, swisstopo |
| **Wetter** | Jetzt, Stunden, 6 Tage; Regenmessung und Wetterstation der Stadt | Open-Meteo, Open Data Stadt St.Gallen |
| **News** | Medienmitteilungen Stadtverwaltung, Stadtpolizei und Kantonspolizei | Open Data Stadt St.Gallen, sg.ch (RSS) |
| **Abfuhr** | Kehricht, Papier, Karton (Abfuhrgebiet H) | Open Data Stadt St.Gallen |

## Aufbau
```
site/                 Web-App (GitHub Pages)
  index.html          die ganze App (HTML, CSS, JavaScript)
  sw.js               Offline-Unterstützung
  data/menus.json     von GitHub erzeugt – nicht von Hand ändern
  vendor/leaflet/     Kartenbibliothek (BSD-Lizenz)
scraper/
  build_data.py       erzeugt site/data/menus.json
  quellen.py          Menü-Quellen (Berit, Gemsli) – neue Anbieter hier eintragen
  berit_menu.py       liest das Berit-PDF; zur Fehlersuche: python scraper/berit_menu.py --raw
  kapo.py             Meldungen der Kantonspolizei (RSS) → site/data/kapo.json
.github/workflows/
  update.yml          liest Menüs aus und veröffentlicht die App (werktags morgens/vormittags, sonntags)
  kapo.yml            stündlich: nur Kantonspolizei-Meldungen holen und veröffentlichen
```
Persönliche Daten (Adresse, Standort) liegen nirgends im Repository. Der Standort wird nur auf dem Handy
verwendet, wenn „Nach Hause“ oder „Haltestelle wechseln“ gedrückt wird.

## Anpassen (in `site/index.html`, ganz oben im Skript)
* `OEV_STATION` – Heim-Haltestelle, `OEV_AUSWEICH` – Ausweichziel und Fussweg in Minuten
* `ABFALL` – Strasse für das Abfuhrgebiet, `bisStunde` – bis wann der heutige Termin angezeigt wird (15 Uhr)
* `WETTER_ORT` – Koordinaten für die Wettervorhersage
* `MODULE` – Reiter (neue einfach ergänzen)

## Lokal testen
```
pip install -r requirements.txt     # zusätzlich: sudo apt install tesseract-ocr tesseract-ocr-deu
python scraper/build_data.py
python -m http.server -d site 8000  # → http://localhost:8000
```

## Automatische Tests
`tests/` prüft die Menü-Auslese (Gemsli-Texterkennung, Berit-PDF-Spalten, Datumslogik inkl. Jahreswechsel),
die Abfuhr-Erinnerung und das Erzeugen von `menus.json` – ohne Internet und ohne echten Push.
Die Tests laufen auf GitHub vor jedem Veröffentlichen; schlägt einer fehl, bleibt die App auf dem letzten Stand.
```
pip install -r requirements-dev.txt
python -m pytest
```
