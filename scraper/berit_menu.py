#!/usr/bin/env python3
"""
berit_menu.py – liest die Wochenmenüs von https://speicher.beritklinik.ch/speisekarten aus.

Ablauf:
  1. Lädt die Speisekarten-Seite und sucht in den eingebetteten Next.js-Daten
     alle Einträge (Titel + PDF-URL) der Akkordeon-Untermenüs.
  2. Lädt das gewünschte Wochenmenü-PDF herunter.
  3. Extrahiert die Gerichte pro Wochentag (Spalten-Layout) und gibt sie als
     Text, JSON, CSV oder Markdown aus.

Installation:   pip install requests pdfplumber
Beispiele:
  python berit_menu.py --list                  # verfügbare Menükarten anzeigen
  python berit_menu.py                         # aktuellstes Wochenmenü als Text
  python berit_menu.py --heute                 # nur das heutige Menü
  python berit_menu.py --woche 23.11.2026 -f json -o menu.json
  python berit_menu.py --alle -f csv -o menues.csv
  python berit_menu.py --pdf datei.pdf         # lokales PDF auswerten
  python berit_menu.py --raw                   # Rohtext (zur Fehlersuche)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
from dataclasses import dataclass, field, asdict

import requests

try:
    import pdfplumber
except ImportError:  # pragma: no cover
    sys.exit("Bitte zuerst installieren:  pip install requests pdfplumber")

SEITE = "https://speicher.beritklinik.ch/speisekarten"
HEADERS = {"User-Agent": "Mozilla/5.0 (berit-menu-reader)"}

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
TAG_RE = re.compile(r"^(" + "|".join(TAGE) + r")\b[,\s]*(.*)$", re.I)
# Preise wie "CHF 18.50", "18.50", "18.–", "Fr. 9.00"
PREIS_RE = re.compile(r"(?:(?:CHF|Fr\.?)\s*)?(\d{1,3}[.,](?:\d{2}|–|-))\s*$")
MONATE = {"jan": 1, "feb": 2, "mär": 3, "mar": 3, "apr": 4, "mai": 5, "jun": 6, "jul": 7,
          "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12}


# --------------------------------------------------------------------------- #
# 1) Menükarten auf der Website finden
# --------------------------------------------------------------------------- #
@dataclass
class Menukarte:
    titel: str
    url: str
    datum: dt.date | None  # Wochenstart, aus dem Titel gelesen

    @property
    def ist_wochenmenu(self) -> bool:
        return "woche" in self.titel.lower()


def finde_menukarten(seite: str = SEITE) -> list[Menukarte]:
    html = requests.get(seite, headers=HEADERS, timeout=30).text
    # Die Akkordeon-Daten stehen escaped im RSC-Payload (self.__next_f.push(...)).
    text = html.replace('\\\\"', '"').replace('\\"', '"').replace("\\u0026", "&")

    karten: list[Menukarte] = []
    gesehen: set[str] = set()
    for m in re.finditer(r'"url":"(https?://[^"]+?\.pdf[^"]*)"', text):
        url = m.group(1)
        basis = url.split("?")[0]
        if basis in gesehen:
            continue
        gesehen.add(basis)
        # nächstgelegener vorangehender "title" = Name des Untermenüs
        davor = text[max(0, m.start() - 3000): m.start()]
        titel = re.findall(r'"title":"([^"]+)"', davor)
        name = titel[-1] if titel else basis.rsplit("/", 1)[-1]
        karten.append(Menukarte(name, url, _datum_aus_titel(name)))

    if not karten:  # Fallback: einfach alle PDF-Links einsammeln
        for url in dict.fromkeys(re.findall(r'https?://[^"\'\s<>]+?\.pdf', text)):
            karten.append(Menukarte(url.rsplit("/", 1)[-1], url, None))
    return karten


def _datum_aus_titel(titel: str) -> dt.date | None:
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", titel)
    if not m:
        return None
    t, mo, j = map(int, m.groups())
    if j < 100:
        j += 2000
    try:
        return dt.date(j, mo, t)
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# 2) PDF auswerten
# --------------------------------------------------------------------------- #
@dataclass
class Gericht:
    beschreibung: str
    preis: str = ""


@dataclass
class Rubrik:
    name: str
    gerichte: list[Gericht] = field(default_factory=list)


@dataclass
class Tag:
    wochentag: str
    datum: str            # wie im PDF, z. B. "30. Nov"
    iso_datum: str = ""   # ergänzt, falls ableitbar
    rubriken: list[Rubrik] = field(default_factory=list)


def _zeilen(words, toleranz=3.0):
    """Wörter zu Zeilen gruppieren (nach y), innerhalb der Zeile nach x sortieren."""
    zeilen = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        for z in zeilen:
            if abs(z["top"] - w["top"]) <= toleranz:
                z["words"].append(w)
                break
        else:
            zeilen.append({"top": w["top"], "words": [w]})
    out = []
    for z in sorted(zeilen, key=lambda z: z["top"]):
        ws = sorted(z["words"], key=lambda w: w["x0"])
        out.append({
            "top": z["top"],
            "bottom": max(w["bottom"] for w in ws),
            "text": " ".join(w["text"] for w in ws).strip(),
            "fonts": {w.get("fontname", "") for w in ws},
            "size": max(w.get("size", 0) for w in ws),
        })
    return out


def _ist_fett(zeile) -> bool:
    return any(re.search(r"bold|black|heavy|semibold|demi", f, re.I) for f in zeile["fonts"])


WOCHENHIT_RE = re.compile(r"^wochen-?hit", re.I)


def parse_pdf(pdf_bytes: bytes) -> list[Tag]:
    return parse_pdf_mit_wochenhit(pdf_bytes)[0]


def parse_pdf_mit_wochenhit(pdf_bytes: bytes) -> tuple[list[Tag], list[Gericht]]:
    """Wie parse_pdf, liefert zusätzlich den Wochenhit (gilt jeden Tag) separat."""
    tage: list[Tag] = []
    wochenhit: list[Gericht] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            words = page.extract_words(extra_attrs=["fontname", "size"], keep_blank_chars=False,
                                       use_text_flow=False, x_tolerance=1.5)
            if not words:
                continue
            # Wochenhit-Block (z. B. Band unten auf der Seite) separat auslesen
            # Aufbau (Berit): links gross "Wochenhit" + "vom … bis …", rechts kleiner Gericht + Preise
            hits = [w for w in words if WOCHENHIT_RE.match(w["text"])]
            if hits:
                h = min(hits, key=lambda w: w["top"])
                # Band = Wörter ab der Wochenhit-Zeile bis zu einer grossen vertikalen Lücke
                band, letzte = [], None
                for w in sorted((w for w in words if w["top"] >= h["top"] - 5), key=lambda w: w["top"]):
                    if letzte is not None and w["top"] - letzte > 40:
                        break
                    band.append(w)
                    letzte = w["top"]
                band_ids = {id(w) for w in band}
                # Gericht-Teil: kleinere Schrift als die Überschrift, rechts davon
                gross = h.get("size", 0)
                rechts = [w for w in band if w["x0"] > h["x1"] + 20 and w.get("size", 0) < gross - 1] \
                    or [w for w in band if w["x0"] > h["x1"] + 40]
                teil = _parse_spalte("Wochenhit", "", _zeilen(rechts))
                for r in teil.rubriken:
                    for g in r.gerichte:
                        # "Als Vorspeise CHF 8.50" -> als Zusatzpreis zum vorherigen Gericht
                        if wochenhit and re.match(r"^(als|als\s+)?\s*(vorspeise|kleine portion|halbe portion)",
                                                  g.beschreibung, re.I):
                            wochenhit[-1].preis = f"{wochenhit[-1].preis} · {g.beschreibung} {g.preis}".strip(" ·")
                        elif g.beschreibung or g.preis:
                            wochenhit.append(g)
                # Band gehört nicht zu den Tagesspalten
                words = [w for w in words if id(w) not in band_ids]
            # Tages-Überschriften finden ("Montag, 30. Nov")
            # (Einzelne Wörter prüfen, da eine Zeile über mehrere Spalten laufen kann.)
            koepfe = []
            for w in words:
                m = TAG_RE.match(w["text"])
                if not m:
                    continue
                # Datum = die folgenden Wörter derselben Zeile, bis zum nächsten Tag / grosser Lücke
                rest, x_end = [], w["x1"]
                for v in sorted((v for v in words if abs(v["top"] - w["top"]) <= 3 and v["x0"] > w["x0"]),
                                key=lambda v: v["x0"]):
                    if TAG_RE.match(v["text"]) or v["x0"] - x_end > 3 * w.get("size", 10):
                        break
                    rest.append(v["text"])
                    x_end = v["x1"]
                datum = " ".join([m.group(2)] + rest).strip(" ,")
                # Fliesstext ("... am Montag gibt es ...") ignorieren: Datum muss mit Zahl beginnen
                if datum[:1].isdigit():
                    koepfe.append((w["x0"], w["top"], m.group(1).capitalize(), datum))
            if not koepfe:
                continue
            koepfe.sort()
            # Spaltengrenzen: von Kopf-x bis zum nächsten Kopf-x
            for i, (x0, top, name, datum) in enumerate(koepfe):
                x1 = koepfe[i + 1][0] if i + 1 < len(koepfe) else page.width
                spalte = [w for w in words if x0 - 5 <= w["x0"] < x1 - 5 and w["top"] > top + 2]
                tage.append(_parse_spalte(name, datum, _zeilen(spalte)))
    # Fallback: Wochenhit als Rubrik innerhalb eines Tages erkannt
    for t in tage:
        for r in list(t.rubriken):
            if WOCHENHIT_RE.match(r.name):
                wochenhit.extend(r.gerichte)
                t.rubriken.remove(r)
    return tage, wochenhit


def _parse_spalte(name: str, datum: str, zeilen) -> Tag:
    tag = Tag(name, datum)
    if not zeilen:
        return tag
    groessen = sorted(z["size"] for z in zeilen)
    median = groessen[len(groessen) // 2]
    rubrik: Rubrik | None = None
    puffer: list[str] = []
    letzte_bottom = None

    def gericht_abschliessen(preis=""):
        nonlocal puffer
        if puffer or preis:
            if rubrik is None:
                tag.rubriken.append(Rubrik(""))
            (rubrik or tag.rubriken[-1]).gerichte.append(Gericht(" ".join(puffer).strip(), preis))
        puffer = []

    for z in zeilen:
        text = z["text"]
        # großer vertikaler Abstand => neues Gericht beginnt
        if letzte_bottom is not None and z["top"] - letzte_bottom > z["size"] * 1.2 and puffer:
            gericht_abschliessen()
        letzte_bottom = z["bottom"]

        pm = PREIS_RE.search(text)
        ist_rubrik = (not pm and len(text) < 40 and
                      (_ist_fett(z) or z["size"] > median + 0.5) and not text[0].isdigit())
        if ist_rubrik:
            gericht_abschliessen()
            rubrik = Rubrik(text)
            tag.rubriken.append(rubrik)
            continue
        if pm:
            rest = text[: pm.start()].strip(" .–-")
            if rest:
                puffer.append(rest)
            gericht_abschliessen(_preis_norm(pm.group(0)))
        else:
            puffer.append(text)
    gericht_abschliessen()
    tag.rubriken = [r for r in tag.rubriken if r.gerichte]
    return tag


def _preis_norm(p: str) -> str:
    p = re.sub(r"^(CHF|Fr\.?)\s*", "", p.strip()).replace(",", ".").replace("-", "–")
    return "CHF " + p


def _iso_ergaenzen(tage: list[Tag], wochenstart: dt.date | None):
    for t in tage:
        m = re.match(r"(\d{1,2})\.?\s*([A-Za-zäÄ]{3})", t.datum)
        if m and m.group(2).lower()[:3] in MONATE:
            jahr = wochenstart.year if wochenstart else dt.date.today().year
            monat = MONATE[m.group(2).lower()[:3]]
            if wochenstart and wochenstart.month == 12 and monat == 1:
                jahr += 1
            try:
                t.iso_datum = dt.date(jahr, monat, int(m.group(1))).isoformat()
                continue
            except ValueError:
                pass
        if wochenstart and t.wochentag in TAGE:
            t.iso_datum = (wochenstart + dt.timedelta(days=TAGE.index(t.wochentag))).isoformat()


# --------------------------------------------------------------------------- #
# 3) Ausgabe
# --------------------------------------------------------------------------- #
def als_text(titel: str, tage: list[Tag]) -> str:
    out = [f"== {titel} =="]
    for t in tage:
        out.append(f"\n{t.wochentag} {t.datum}".rstrip())
        for r in t.rubriken:
            if r.name:
                out.append(f"  [{r.name}]")
            for g in r.gerichte:
                out.append(f"   - {g.beschreibung}" + (f"  ({g.preis})" if g.preis else ""))
    return "\n".join(out)


def als_markdown(titel: str, tage: list[Tag]) -> str:
    out = [f"# {titel}"]
    for t in tage:
        out.append(f"\n## {t.wochentag} {t.datum}".rstrip())
        for r in t.rubriken:
            if r.name:
                out.append(f"\n**{r.name}**\n")
            for g in r.gerichte:
                out.append(f"- {g.beschreibung}" + (f" — {g.preis}" if g.preis else ""))
    return "\n".join(out)


def zeilen_flach(titel: str, tage: list[Tag]):
    for t in tage:
        for r in t.rubriken:
            for g in r.gerichte:
                yield {"menukarte": titel, "wochentag": t.wochentag, "datum": t.iso_datum or t.datum,
                       "rubrik": r.name, "gericht": g.beschreibung, "preis": g.preis}


# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description="Wochenmenüs der Berit Klinik Speicher auslesen")
    ap.add_argument("--list", action="store_true", help="verfügbare Menükarten anzeigen")
    ap.add_argument("--woche", help="Wochenmenü nach Startdatum, z. B. 30.11.2026")
    ap.add_argument("--alle", action="store_true", help="alle Wochenmenüs auslesen")
    ap.add_argument("--heute", action="store_true", help="nur das Menü von heute")
    ap.add_argument("--pdf", help="lokale PDF-Datei statt Download")
    ap.add_argument("-f", "--format", choices=["text", "json", "csv", "md"], default="text")
    ap.add_argument("-o", "--output", help="Ausgabedatei (Standard: Bildschirm)")
    ap.add_argument("--raw", action="store_true", help="Rohtext der PDFs ausgeben (Fehlersuche)")
    a = ap.parse_args(argv)

    if a.pdf:
        with open(a.pdf, "rb") as fh:
            auswahl = [(Menukarte(a.pdf, a.pdf, _datum_aus_titel(a.pdf)), fh.read())]
    else:
        karten = finde_menukarten()
        if not karten:
            sys.exit("Keine Menükarten auf der Seite gefunden.")
        if a.list:
            for k in karten:
                print(f"{k.titel:30} {k.url}")
            return
        wochen = [k for k in karten if k.ist_wochenmenu] or karten
        if a.woche:
            ziel = _datum_aus_titel(a.woche)
            wochen = [k for k in wochen if k.datum == ziel or a.woche in k.titel]
            if not wochen:
                sys.exit(f"Kein Wochenmenü für {a.woche} gefunden. Verfügbar: "
                         + ", ".join(k.titel for k in karten))
        elif a.heute:
            heute = dt.date.today()
            passend = [k for k in wochen if k.datum and k.datum <= heute < k.datum + dt.timedelta(days=7)]
            wochen = passend or wochen[:1]
        elif not a.alle:
            wochen = sorted(wochen, key=lambda k: k.datum or dt.date.min, reverse=True)[:1]
        auswahl = [(k, requests.get(k.url, headers=HEADERS, timeout=60).content) for k in wochen]

    if a.raw:
        for k, daten in auswahl:
            print(f"===== {k.titel} =====")
            with pdfplumber.open(io.BytesIO(daten)) as pdf:
                for i, p in enumerate(pdf.pages, 1):
                    print(f"--- Seite {i} ---\n{p.extract_text(layout=True) or ''}")
        return

    ergebnis = []
    for k, daten in auswahl:
        tage = parse_pdf(daten)
        _iso_ergaenzen(tage, k.datum)
        if a.heute:
            h = dt.date.today().isoformat()
            tage = [t for t in tage if t.iso_datum == h]
        ergebnis.append((k, tage))

    if a.format == "json":
        txt = json.dumps([{"menukarte": k.titel, "url": k.url,
                           "wochenstart": k.datum.isoformat() if k.datum else None,
                           "tage": [asdict(t) for t in tage]} for k, tage in ergebnis],
                         ensure_ascii=False, indent=2)
    elif a.format == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, ["menukarte", "wochentag", "datum", "rubrik", "gericht", "preis"],
                           delimiter=";")
        w.writeheader()
        for k, tage in ergebnis:
            w.writerows(zeilen_flach(k.titel, tage))
        txt = buf.getvalue()
    else:
        f = als_markdown if a.format == "md" else als_text
        txt = "\n\n".join(f(k.titel, tage) for k, tage in ergebnis)
        if a.heute and not any(t for _, t in ergebnis):
            txt += "\n(Für heute ist kein Menü eingetragen.)"

    if a.output:
        # utf-8-sig, damit Excel die Umlaute in CSV korrekt anzeigt
        with open(a.output, "w", encoding="utf-8-sig" if a.format == "csv" else "utf-8", newline="") as fh:
            fh.write(txt)
        print(f"Gespeichert: {a.output}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(txt)


if __name__ == "__main__":
    main()
