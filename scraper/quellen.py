"""
Menü-Quellen für die App. Jede Quelle ist eine Funktion (montag) -> QuellenErgebnis.

  * Berit Klinik Speicher – Wochenmenü-PDF (Auslesen in berit_menu.py)
  * Gemsli Teufen         – Menübild, per Texterkennung (tesseract) ausgelesen

Neue Anbieter: Funktion schreiben und in QUELLEN eintragen.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import shutil
import subprocess
import tempfile
import traceback
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import quote, urljoin

import berit_menu
import requests

import netz

HEADERS = {"User-Agent": "Mozilla/5.0 (assistant-menu-reader)"}


@dataclass
class Eintrag:
    datum: str          # ISO, z. B. 2026-11-30 (leer bei Wochenangeboten)
    gericht: str
    preis: str = ""
    rubrik: str = ""


@dataclass
class QuellenErgebnis:
    id: str
    name: str
    farbe: str
    link: str
    info: str = ""
    bild: str = ""                                    # Originalbild des Menüs
    dokument: str = ""                                # PDF-Link
    eintraege: list[Eintrag] = field(default_factory=list)
    woche: list[Eintrag] = field(default_factory=list)  # gilt jeden Tag (z. B. Berit Wochenhit)
    fehler: str = ""                                  # kurze Meldung für die App
    notiz: str = ""                                   # Info des Anbieters (z. B. «diese Woche kein Menü»), kein Fehler
    details: str = ""                                 # technischer Fehlertext (in der App unter "Infos")


# --------------------------------------------------------------------------- #
# Berit Klinik Speicher (PDF)
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=None)
def _berit_karten():
    return [k for k in berit_menu.finde_menukarten() if k.ist_wochenmenu]


@lru_cache(maxsize=None)
def _download(url: str) -> bytes:
    return netz.hole(url, HEADERS, 60).content


def lade_berit(montag: dt.date) -> QuellenErgebnis:
    r = QuellenErgebnis("berit", "Berit Speicher", "#2f7d5b", berit_menu.SEITE)
    karten = _berit_karten()
    # Karte gehört zur Woche ihres Datums (auch wenn sie z. B. nach Ostermontag erst am Dienstag beginnt)
    passend = [k for k in karten if k.datum and berit_menu.montag_von(k.datum) == montag]
    if not passend:
        verf = ", ".join(k.titel for k in karten) or "keine"
        r.fehler = f"Für diese Woche ist noch kein Wochenmenü online (verfügbar: {verf})."
        return r
    karte = passend[0]
    r.dokument, r.info = karte.url, karte.titel
    tage, wochenhit = berit_menu.parse_pdf_mit_wochenhit(_download(karte.url))
    berit_menu.iso_ergaenzen(tage, montag)
    r.woche = [Eintrag("", re.sub(r"^wochen-?hit[:\s]*", "", g.beschreibung, flags=re.I).strip(), g.preis, "Wochenhit")
               for g in wochenhit if g.beschreibung or g.preis]
    for t in tage:
        for rub in t.rubriken:
            if re.search(r"abend|nacht|dinner", rub.name, re.I):      # nur Mittagessen
                continue
            for g in rub.gerichte:
                r.eintraege.append(Eintrag(t.iso_datum, _kuerzen(g.beschreibung), g.preis, rub.name))
    if not r.eintraege:
        r.fehler = "PDF gefunden, aber keine Gerichte erkannt – bitte PDF direkt öffnen."
    return r


def _kuerzen(text: str) -> str:
    return re.sub(r"^vegetarische\s+variante\s*:?\s*", "Vegi: ", text, flags=re.I)


# --------------------------------------------------------------------------- #
# Gemsli Teufen (Menübild -> Texterkennung)
# --------------------------------------------------------------------------- #
GEMSLI_SEITE = "https://gemsli-teufen.ch/essen-oeber-dgasse-take-away/"
# Umwege, falls der Gemsli-Server die GitHub-Server nicht durchlässt: Seite über einen Lesedienst (liefert das HTML),
# Bilder über einen Bild-Zwischenspeicher. Beide holen nur die öffentliche Seite bzw. das öffentliche Bild.
GEMSLI_SEITE_UMWEG = "https://r.jina.ai/" + GEMSLI_SEITE
GEMSLI_BILD_UMWEG = "https://images.weserv.nl/?url="
# Hinweis statt Menü, z. B. «In der Weihnachtswoche können wir keine Mittagsmenü anbieten.»
GEMSLI_KEIN_MENU_RE = re.compile(r"kein(?:e|en)?\s+(?:Mittags)?men[üu]|geschlossen|Betriebsferien|Ferien", re.I)
TAG_KURZ = {"mo": 0, "di": 1, "mi": 2, "do": 3, "fr": 4, "sa": 5, "so": 6}
MONATE = {"januar": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3, "mär": 3, "april": 4, "apr": 4,
          "mai": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9,
          "oktober": 10, "okt": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12}
# "Mo 30. November Siedwurst, ..." oder ausgeschrieben "Montag 28. Dezember Salat"
# Das Gemsli setzt Mediävalziffern ("11." sieht aus wie "ıı."): die Texterkennung liest den Tag oft als
# Buchstaben (o, l, I, i, |, ü …) oder mit Komma statt Punkt. Darum: Tag = beliebige 1–3 Zeichen vor dem
# Monatsnamen; lässt er sich nicht lesen, wird das Datum aus dem Wochentag bestimmt.
_MONATS_RE = "|".join(sorted(MONATE, key=len, reverse=True))
GEMSLI_TAG_RE = re.compile(
    rf"^(Mo(?:ntag)?|Di(?:enstag)?|Mi(?:ttwoch)?|Do(?:nnerstag)?|Fr(?:eitag)?|Sa(?:mstag)?|So(?:nntag)?)\b[\s.,:;]*(\S{{1,3}}?)[\s.,:;]*({_MONATS_RE})\b\.?\s*(.*)$", re.I)
GEMSLI_PREIS_RE = re.compile(r"^(?:Fr|CHF)\.?\s*([0-9oOlIi|]{1,3}[.,][0-9oOlIi|–-]{1,2})\s*$", re.I)


def _ziffern(s: str) -> str:
    return s.translate(str.maketrans("oOlIi|!", "0011111"))


@lru_cache(maxsize=None)
def _gemsli_bilder() -> tuple[str, ...]:
    # Die Seite kommt gelegentlich ohne Menübild zurück (z. B. während sie bearbeitet wird oder aus einem
    # Zwischenspeicher) -> wie bei Netzfehlern nach einer Pause nochmals laden.
    for pause in (*netz.PAUSEN, None):
        antwort = netz.hole_mit_umweg(GEMSLI_SEITE, GEMSLI_SEITE_UMWEG, {**HEADERS, "X-Return-Format": "html"}, 60)
        if getattr(antwort, "status_code", 200) >= 400:   # abgewiesen: nicht als «kein Bild» melden und nicht nachhaken
            raise requests.HTTPError(f"Gemsli-Seite: HTTP {antwort.status_code}")
        seite = antwort.text
        bilder = _gemsli_bilder_aus(seite)
        if bilder or pause is None:
            break
        print(f"  Gemsli: kein Menübild auf der Seite ({len(seite)} Zeichen) – neuer Versuch in {pause} s")
        netz.time.sleep(pause)
    return bilder


def _gemsli_bilder_aus(seite: str) -> tuple[str, ...]:
    bilder = []
    for m in re.finditer(r'<img[^>]+?src="([^"]+)"', seite):
        url = urljoin(GEMSLI_SEITE, html.unescape(m.group(1)))
        if "/wp-content/uploads/" in url and not re.search(r"logo|icon|favicon", url, re.I):
            url = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", url)  # Originalgrösse statt Vorschaubild
            if url not in bilder:
                bilder.append(url)
    bilder.sort(key=lambda u: (re.search(r"/uploads/(\d{4}/\d{2})/", u) or [None, ""])[1], reverse=True)
    return tuple(bilder)


@lru_cache(maxsize=None)
def _ocr(url: str) -> str:
    exe = shutil.which("tesseract")
    if not exe:
        return ""
    fd, pfad = tempfile.mkstemp(suffix=".png")
    try:
        with os.fdopen(fd, "wb") as f:
            umweg = GEMSLI_BILD_UMWEG + quote(re.sub(r"^https?://", "", url), safe="")
            f.write(netz.hole_mit_umweg(url, umweg, HEADERS, 60).content)
        return subprocess.run([exe, pfad, "-", "-l", "deu", "--psm", "6"],
                              capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
    finally:
        os.remove(pfad)


def lade_gemsli(montag: dt.date) -> QuellenErgebnis:
    r = QuellenErgebnis("gemsli", "Gemsli Teufen", "#b5562f", GEMSLI_SEITE,
                        info="Bestellung bis 11:00 unter 071 333 11 44 · Abholung 11:30–13:00")
    bilder = _gemsli_bilder()
    if not bilder:
        r.fehler = "Kein Menübild gefunden"
        return r
    r.bild = bilder[0]
    if not shutil.which("tesseract"):
        r.fehler = "Keine Texterkennung verfügbar – siehe Originalbild."
        return r
    gelesen = unsicher = False
    notiz = ""
    for url in bilder[:4]:
        text = _ocr(url)
        eintraege = _gemsli_lesen(text, montag)
        if not eintraege:
            notiz = notiz or _gemsli_notiz(text)
            if notiz and r.bild == bilder[0]:
                r.bild = url
            continue
        gelesen = True
        unsicher = unsicher or not eintraege.sicher
        if _passt_zur_woche(eintraege, montag):
            r.bild, r.eintraege = url, eintraege
            return r
    if notiz:     # Bild mit Hinweis statt Menü (Festtage, Ferien …) -> als Info zeigen, nicht als Fehler
        r.notiz = notiz
    elif unsicher:  # Gerichte lesbar, aber kein Datum -> Woche unklar, Bild zum Selbst-Nachsehen zeigen
        r.fehler = "Datum im Menübild nicht lesbar – siehe Bild."
    elif gelesen:   # Menübilder lesbar, aber für eine andere Woche -> diese Woche nichts anzeigen
        r.bild = ""
        r.fehler = "Für diese Woche ist noch kein Menü online."
    else:
        r.fehler = "Menübild konnte nicht automatisch gelesen werden – siehe Bild."
    return r


def _gemsli_notiz(text: str) -> str:
    """Satz aus einem Hinweisbild ohne Gerichte, der sagt, dass es kein Menü gibt (sonst "")."""
    zeilen = " ".join(z.strip() for z in text.splitlines() if z.strip())
    for satz in re.split(r"(?<=[.!])\s+", zeilen):
        if GEMSLI_KEIN_MENU_RE.search(satz):
            return satz.strip(" |")[:160]
    return ""


class _GemsliListe(list):
    """Gerichte eines Menübilds; sicher = mindestens ein Datum passte zu seinem Wochentag (Woche bekannt)."""
    sicher = True


def _passt_zur_woche(eintraege: list[Eintrag], montag: dt.date) -> bool:
    """Mehrheit der Tage liegt in der Woche ab montag – und die Woche des Bilds ist überhaupt bekannt.
    Ohne ein einziges sicher gelesenes Datum fallen in _gemsli_lesen alle Tage auf die gesuchte Woche;
    so ein Bild könnte genauso gut das der Vorwoche sein und wird darum nicht als aktuell angenommen."""
    if not getattr(eintraege, "sicher", True):
        return False
    von, bis = montag.isoformat(), (montag + dt.timedelta(days=6)).isoformat()
    drin = sum(von <= e.datum <= bis for e in eintraege)
    return drin * 2 > len(eintraege)


def _gemsli_lesen(text: str, montag: dt.date) -> list[Eintrag]:
    eintraege, aktuell = _GemsliListe(), None
    wochentage, sichere_montage = [], []
    for zeile in (z.strip() for z in text.splitlines()):
        if not zeile:
            continue
        pm = GEMSLI_PREIS_RE.match(zeile)
        tm = None if pm else GEMSLI_TAG_RE.match(zeile)
        if tm:
            wt = TAG_KURZ[tm.group(1)[:2].lower()]
            monat = MONATE[tm.group(3).lower()]
            jahr = montag.year + (montag.month == 12 and monat == 1) - (montag.month == 1 and monat == 12)
            try:
                datum = dt.date(jahr, monat, int(_ziffern(tm.group(2))))
                if datum.weekday() == wt:            # Zahl passt zum Wochentag -> sicher gelesen
                    sichere_montage.append(datum - dt.timedelta(days=wt))
            except ValueError:
                pass
            aktuell = Eintrag("", tm.group(4).strip(), "", "Mittagsmenü")
            eintraege.append(aktuell)
            wochentage.append(wt)
        elif pm and aktuell:
            aktuell.preis = "CHF " + _ziffern(pm.group(1)).replace(",", ".")
            aktuell = None
        elif aktuell:
            if aktuell.gericht.lower() in ("salat", "suppe"):   # Vorspeise steht allein auf der ersten Zeile
                aktuell.gericht += ","
            aktuell.gericht = f"{aktuell.gericht} {zeile}".strip()
    # Woche des Menübilds: aus den sicher gelesenen Tagen (häufigster Montag); sonst die gesuchte Woche.
    # Jedes Gericht kommt dann auf seinen Wochentag – auch wenn die Zahl falsch gelesen wurde.
    bild_montag = max(sorted(set(sichere_montage)), key=sichere_montage.count) if sichere_montage else montag
    eintraege.sicher = bool(sichere_montage)
    for e, wt in zip(eintraege, wochentage):
        e.datum = (bild_montag + dt.timedelta(days=wt)).isoformat()
        e.gericht = re.sub(r"\s+,", ",", re.sub(r"-\s+(?=[A-ZÄÖÜ])", "-", e.gericht)).strip(" ,")
    return eintraege


# --------------------------------------------------------------------------- #
QUELLEN = [lade_berit, lade_gemsli]


def hole_alle(montag: dt.date) -> list[QuellenErgebnis]:
    """Alle Quellen für eine Woche. Eine kaputte Quelle blockiert die anderen nicht."""
    ergebnisse = []
    for f in QUELLEN:
        try:
            ergebnisse.append(f(montag))
        except Exception as e:
            traceback.print_exc()
            name = f.__name__.replace("lade_", "")
            ergebnisse.append(QuellenErgebnis(name, name.capitalize(), "#777", "", fehler=netz.kurzer_fehler(e),
                                              details=f"{type(e).__name__}: {e}"))
    return ergebnisse
