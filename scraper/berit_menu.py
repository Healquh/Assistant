#!/usr/bin/env python3
"""
berit_menu.py – liest die Wochenmenüs von https://speicher.beritklinik.ch/speisekarten aus.

  1. Findet auf der Speisekarten-Seite (eingebettete Next.js-Daten) alle Menükarten mit PDF-Link.
  2. Liest aus dem Wochenmenü-PDF die Gerichte pro Wochentag (Spalten-Layout) und den Wochenhit.

Wird von quellen.py genutzt. Zur Fehlersuche auch direkt aufrufbar:
  python scraper/berit_menu.py            # aktuellstes Wochenmenü als Text
  python scraper/berit_menu.py --list     # verfügbare Menükarten
  python scraper/berit_menu.py --raw      # Rohtext des PDFs
  python scraper/berit_menu.py --pdf datei.pdf
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import re
import sys
from dataclasses import dataclass, field

import netz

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
    html = netz.hole(seite, HEADERS, 30).text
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


def _wochenhit_aus_woertern(words) -> tuple[list[Gericht], list]:
    """Wochenhit-Band (z. B. unten auf der Seite) auslesen.
    Aufbau (Berit): links gross "Wochenhit" + "vom … bis …", rechts kleiner Gericht + Preise.
    Gibt (Gerichte, übrige Wörter ohne das Band) zurück."""
    hits = [w for w in words if WOCHENHIT_RE.match(w["text"])]
    if not hits:
        return [], words
    h = min(hits, key=lambda w: w["top"])
    # Der Gericht-Text rechts ist vertikal zentriert und kann ÜBER der Überschrift beginnen:
    # nach oben erweitern, solange der Zeilenabstand klein bleibt (die Tagesspalten darüber sind weit weg)
    oben = h["top"]
    for w in sorted((w for w in words if w["top"] < h["top"] - 5 and w["x0"] > h["x1"] + 20),
                    key=lambda w: -w["top"]):
        if oben - w["top"] > 2.2 * max(w.get("size", 10), 1):
            break
        oben = w["top"]
    # Band = Wörter ab der obersten Zeile bis zu einer grossen vertikalen Lücke
    band, letzte = [], None
    for w in sorted((w for w in words if w["top"] >= min(oben, h["top"]) - 5), key=lambda w: w["top"]):
        if letzte is not None and w["top"] - letzte > 40:
            break
        band.append(w)
        letzte = w["top"]
    band_ids = {id(w) for w in band}
    # Gericht-Teil: kleinere Schrift als die Überschrift, rechts davon
    gross = h.get("size", 0)
    rechts = [w for w in band if w["x0"] > h["x1"] + 20 and w.get("size", 0) < gross - 1] \
        or [w for w in band if w["x0"] > h["x1"] + 40]
    gerichte: list[Gericht] = []
    for r in _parse_spalte("Wochenhit", "", _zeilen(rechts)).rubriken:
        for g in r.gerichte:
            # "Als Vorspeise CHF 8.50" -> als Zusatzpreis zum vorherigen Gericht
            if gerichte and re.match(r"^(als\s+)?(vorspeise|kleine portion|halbe portion)", g.beschreibung, re.I):
                gerichte[-1].preis = f"{gerichte[-1].preis} · {g.beschreibung} {g.preis}".strip(" ·")
            elif g.beschreibung or g.preis:
                gerichte.append(g)
    # Band gehört nicht zu den Tagesspalten
    return gerichte, [w for w in words if id(w) not in band_ids]


def parse_pdf_mit_wochenhit(pdf_bytes: bytes) -> tuple[list[Tag], list[Gericht]]:
    """Liest die Tagesspalten und – separat – den Wochenhit (gilt jeden Tag)."""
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
            gefunden, words = _wochenhit_aus_woertern(words)
            wochenhit.extend(gefunden)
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


def montag_von(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def iso_ergaenzen(tage: list[Tag], wochenstart: dt.date | None):
    """wochenstart = Montag der Woche (Tage ohne lesbares Datum: Montag + Wochentag)."""
    for t in tage:
        m = re.match(r"(\d{1,2})\.?\s*([A-Za-zäÄ]{3})", t.datum)
        if m and m.group(2).lower()[:3] in MONATE:
            jahr = wochenstart.year if wochenstart else dt.date.today().year
            monat = MONATE[m.group(2).lower()[:3]]
            if wochenstart:   # Woche über den Jahreswechsel, in beide Richtungen
                jahr += (wochenstart.month == 12 and monat == 1) - (wochenstart.month == 1 and monat == 12)
            try:
                t.iso_datum = dt.date(jahr, monat, int(m.group(1))).isoformat()
                continue
            except ValueError:
                pass
        if wochenstart and t.wochentag in TAGE:
            t.iso_datum = (wochenstart + dt.timedelta(days=TAGE.index(t.wochentag))).isoformat()


# --------------------------------------------------------------------------- #
# 3) Fehlersuche über die Kommandozeile
# --------------------------------------------------------------------------- #
def als_text(titel: str, tage: list[Tag], wochenhit: list[Gericht]) -> str:
    out = [f"== {titel} =="]
    for g in wochenhit:
        out.append(f"[Wochenhit] {g.beschreibung}" + (f"  ({g.preis})" if g.preis else ""))
    for t in tage:
        out.append(f"\n{t.wochentag} {t.datum}".rstrip())
        for r in t.rubriken:
            if r.name:
                out.append(f"  [{r.name}]")
            for g in r.gerichte:
                out.append(f"   - {g.beschreibung}" + (f"  ({g.preis})" if g.preis else ""))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Wochenmenü der Berit Klinik Speicher auslesen (Fehlersuche)")
    ap.add_argument("--list", action="store_true", help="verfügbare Menükarten anzeigen")
    ap.add_argument("--pdf", help="lokale PDF-Datei statt Download")
    ap.add_argument("--raw", action="store_true", help="Rohtext des PDFs ausgeben")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if a.pdf:
        with open(a.pdf, "rb") as fh:
            karte, daten = Menukarte(a.pdf, a.pdf, _datum_aus_titel(a.pdf)), fh.read()
    else:
        karten = finde_menukarten()
        if a.list:
            for k in karten:
                print(f"{k.titel:30} {k.url}")
            return
        wochen = sorted([k for k in karten if k.ist_wochenmenu] or karten,
                        key=lambda k: k.datum or dt.date.min, reverse=True)
        if not wochen:
            sys.exit("Keine Menükarten auf der Seite gefunden.")
        karte = wochen[0]
        daten = netz.hole(karte.url, HEADERS, 60).content

    if a.raw:
        with pdfplumber.open(io.BytesIO(daten)) as pdf:
            for i, p in enumerate(pdf.pages, 1):
                print(f"--- Seite {i} ---\n{p.extract_text(layout=True) or ''}")
        return
    tage, wochenhit = parse_pdf_mit_wochenhit(daten)
    iso_ergaenzen(tage, montag_von(karte.datum) if karte.datum else None)
    print(als_text(karte.titel, tage, wochenhit))


if __name__ == "__main__":
    main()
