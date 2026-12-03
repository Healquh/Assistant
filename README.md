# Assistant

Persönliche Web-App fürs Handy (St. Gallen, Guggeien):

| Reiter | Inhalt | Quelle |
|---|---|---|
| **Heute** | Datum + Wetter, nächste 2 Busse, Wochenhit + Mittagsmenüs, neueste Mitteilungen, nächste Abfuhr | alle unten |
| **Menüs** | Wochenmenüs Berit Speicher (PDF, inkl. Wochenhit) und Gemsli Teufen (Menübild, Texterkennung) | von GitHub vorab ausgelesen |
| **ÖV** | Abfahrten Guggeien, „Nach Hause“ (inkl. schnellste Route und Ausweichziel Neudorf), Haltestelle wechseln, Karte | transport.opendata.ch, swisstopo |
| **Wetter** | Jetzt, Stunden, 6 Tage; Regenmessung und Wetterstation der Stadt | Open-Meteo, Open Data Stadt St.Gallen |
| **News** | Medienmitteilungen Stadtverwaltung und Stadtpolizei | Open Data Stadt St.Gallen |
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
  abfuhr_push.py      Push-Erinnerung am Vorabend (ntfy)
.github/workflows/
  update.yml          liest Menüs aus und veröffentlicht die App (werktags morgens/vormittags, sonntags)
  abfuhr-push.yml     täglich ca. 18 Uhr: „Morgen: Kehricht“ usw.
```
Persönliche Daten (Adresse, Standort) liegen nirgends im Repository. Der Standort wird nur auf dem Handy
verwendet, wenn „Nach Hause“ oder „Haltestelle wechseln“ gedrückt wird.

## Anpassen (in `site/index.html`, ganz oben im Skript)
* `OEV_STATION` – Heim-Haltestelle, `OEV_AUSWEICH` – Ausweichziel und Fussweg in Minuten
* `ABFALL` – Strasse für das Abfuhrgebiet, `bisStunde` – bis wann der heutige Termin angezeigt wird (15 Uhr)
* `WETTER_ORT` – Koordinaten für die Wettervorhersage
* `MODULE` – Reiter (neue einfach ergänzen)

## Push-Erinnerung einrichten
App **ntfy** installieren, geheimen Kanal abonnieren, dann `gh secret set NTFY_TOPIC --body "<kanal>"`.
Test: `gh workflow run abfuhr-push.yml`.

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
