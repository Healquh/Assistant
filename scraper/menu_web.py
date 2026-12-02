#!/usr/bin/env python3
"""
menu_web.py – lokale Weboberfläche: Wochenmenüs mehrerer Anbieter auf einen Blick.

Quellen (erweiterbar, siehe QUELLEN unten):
  * Berit Klinik Speicher  – Wochenmenü-PDF  (nutzt berit_menu.py)
  * Gemsli Teufen          – Menübild, per Texterkennung (tesseract) ausgelesen

Windows: siehe build_windows.bat (erzeugt Wochenmenues.exe).
Voraussetzungen (WSL / Debian / Ubuntu):
  sudo apt install tesseract-ocr tesseract-ocr-deu
  ~/berit-venv/bin/pip install requests pdfplumber

Start:
  ~/berit-venv/bin/python menu_web.py            -> http://localhost:8080
  ~/berit-venv/bin/python menu_web.py --port 9000
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass, asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlparse, parse_qs

import requests

import berit_menu

CACHE_SEKUNDEN = 3 * 3600
NUR_MITTAG = True   # Abendmenüs ausblenden
HEADERS = {"User-Agent": "Mozilla/5.0 (menu-wochenuebersicht)"}
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


@dataclass
class Eintrag:
    datum: str          # ISO, z. B. 2026-11-30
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
    bild: str = ""          # z. B. Originalbild des Menüs
    dokument: str = ""      # z. B. PDF-Link
    eintraege: list = None
    woche: list = None      # Angebote, die jeden Tag gelten (z. B. Berit Wochenhit)
    fehler: str = ""


# --------------------------------------------------------------------------- #
# Quelle 1: Berit Klinik Speicher (PDF)
# --------------------------------------------------------------------------- #
def lade_berit(montag: dt.date) -> QuellenErgebnis:
    r = QuellenErgebnis("berit", "Berit Speicher", "#2f7d5b", berit_menu.SEITE, eintraege=[])
    karten = [k for k in berit_menu.finde_menukarten() if k.ist_wochenmenu]
    passend = [k for k in karten if k.datum and k.datum <= montag + dt.timedelta(days=6)
               and k.datum + dt.timedelta(days=7) > montag]
    if not passend:
        verf = ", ".join(k.titel for k in karten) or "keine"
        r.fehler = f"Für diese Woche ist noch kein Wochenmenü online (verfügbar: {verf})."
        return r
    karte = passend[0]
    r.dokument = karte.url
    r.info = karte.titel
    pdf = requests.get(karte.url, headers=HEADERS, timeout=60).content
    tage, wochenhit = berit_menu.parse_pdf_mit_wochenhit(pdf)
    berit_menu._iso_ergaenzen(tage, karte.datum)
    r.woche = [Eintrag("", re.sub(r"^wochen-?hit[:\s]*", "", g.beschreibung, flags=re.I).strip(), g.preis,
                       "Wochenhit") for g in wochenhit if g.beschreibung or g.preis]
    for t in tage:
        for rub in t.rubriken:
            if NUR_MITTAG and re.search(r"abend|nacht|dinner", rub.name, re.I):
                continue
            for g in rub.gerichte:
                r.eintraege.append(Eintrag(t.iso_datum, kuerzen(g.beschreibung), g.preis, rub.name))
    if not r.eintraege:
        r.fehler = "PDF gefunden, aber keine Gerichte erkannt – bitte PDF direkt öffnen."
    return r


def kuerzen(text: str) -> str:
    """Lange Standardbezeichnungen abkürzen."""
    return re.sub(r"^vegetarische\s+variante\s*:?\s*", "Vegi: ", text, flags=re.I)


# --------------------------------------------------------------------------- #
# Quelle 2: Gemsli Teufen (Menübild -> OCR)
# --------------------------------------------------------------------------- #
GEMSLI_SEITE = "https://gemsli-teufen.ch/essen-oeber-dgasse-take-away/"
TAG_KURZ = {"mo": 0, "di": 1, "mi": 2, "do": 3, "fr": 4, "sa": 5, "so": 6}
MONATE = {"januar": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3, "mär": 3, "april": 4, "apr": 4,
          "mai": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9,
          "oktober": 10, "okt": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12}
# "Mo 30. November Siedwurst, ..."  (OCR liest Mediävalziffern evtl. als o/O/l)
GEMSLI_TAG_RE = re.compile(r"^(Mo|Di|Mi|Do|Fr|Sa|So)\b\.?\s+([0-9oOlI]{1,2})\.?\s*([A-Za-zÄäÖöÜü]+)\s*(.*)$")
GEMSLI_PREIS_RE = re.compile(r"^(?:Fr|CHF)\.?\s*([0-9oOlI]{1,3}[.,][0-9oOlI–-]{1,2})\s*$", re.I)


def _ziffern(s: str) -> str:
    return s.translate(str.maketrans("oOlI", "0011"))


def lade_gemsli(montag: dt.date) -> QuellenErgebnis:
    r = QuellenErgebnis("gemsli", "Gemsli Teufen", "#b5562f", GEMSLI_SEITE, eintraege=[],
                        info="Bestellung bis 11:00 unter 071 333 11 44 · Abholung 11:30–13:00")
    seite = requests.get(GEMSLI_SEITE, headers=HEADERS, timeout=30).text
    # Inhaltsbilder aus wp-content/uploads (Logos/Icons ausgenommen), neueste zuerst
    bilder = []
    for m in re.finditer(r'<img[^>]+?src="([^"]+)"', seite):
        url = urljoin(GEMSLI_SEITE, html.unescape(m.group(1)))
        if "/wp-content/uploads/" in url and not re.search(r"logo|icon|favicon", url, re.I):
            url = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", url)  # Originalgrösse statt Thumbnail
            if url not in bilder:
                bilder.append(url)
    bilder.sort(key=lambda u: (re.search(r"/uploads/(\d{4}/\d{2})/", u) or [None, ""])[1], reverse=True)
    if not bilder:
        r.fehler = "Kein Menübild auf der Seite gefunden."
        return r
    if not ocr_verfuegbar():
        r.bild = bilder[0]
        r.fehler = "Keine Texterkennung verfügbar – siehe Originalbild."
        return r

    for url in bilder[:4]:
        eintraege = _gemsli_ocr(requests.get(url, headers=HEADERS, timeout=60).content, montag)
        if eintraege:
            r.bild, r.eintraege = url, eintraege
            break
    else:
        r.bild = bilder[0]
        r.fehler = "Menübild konnte nicht automatisch gelesen werden – siehe Bild."
    return r


def _gemsli_ocr(bild: bytes, montag: dt.date) -> list[Eintrag]:
    text = ocr_text(bild)
    eintraege, aktuell = [], None
    for zeile in (z.strip() for z in text.splitlines()):
        if not zeile:
            continue
        pm = GEMSLI_PREIS_RE.match(zeile)
        tm = None if pm else GEMSLI_TAG_RE.match(zeile)
        if tm and tm.group(3).lower() in MONATE:
            tag = int(_ziffern(tm.group(2)))
            monat = MONATE[tm.group(3).lower()]
            jahr = montag.year + (1 if montag.month == 12 and monat == 1 else 0) \
                               - (1 if montag.month == 1 and monat == 12 else 0)
            try:
                datum = dt.date(jahr, monat, tag)
            except ValueError:
                datum = montag + dt.timedelta(days=TAG_KURZ[tm.group(1).lower()])
            aktuell = Eintrag(datum.isoformat(), tm.group(4).strip(), "", "Mittagsmenü")
            eintraege.append(aktuell)
        elif pm and aktuell:
            aktuell.preis = "CHF " + _ziffern(pm.group(1)).replace(",", ".")
            aktuell = None
        elif aktuell:
            aktuell.gericht = (aktuell.gericht + " " + zeile).strip()
    for e in eintraege:
        e.gericht = re.sub(r"\s+,", ",", re.sub(r"-\s+(?=[A-ZÄÖÜ])", "-", e.gericht)).strip(" ,")
    return eintraege


# --------------------------------------------------------------------------- #
# Texterkennung: Windows-eigene OCR (Windows 10/11) oder Tesseract
# --------------------------------------------------------------------------- #
TESSERACT_PFADE = [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                   r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]


def _tesseract() -> str | None:
    return shutil.which("tesseract") or next((p for p in TESSERACT_PFADE if os.path.exists(p)), None)


def _windows_ocr_modul():
    if sys.platform != "win32":
        return None
    try:
        from winrt.windows.media.ocr import OcrEngine  # noqa: F401
        return True
    except Exception:
        return None


def ocr_verfuegbar() -> bool:
    return bool(_windows_ocr_modul() or _tesseract())


def ocr_text(bild: bytes) -> str:
    if _windows_ocr_modul():
        try:
            return _windows_ocr(bild)
        except Exception:
            traceback.print_exc()
    exe = _tesseract()
    if not exe:
        return ""
    fd, pfad = tempfile.mkstemp(suffix=".png")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(bild)
        return subprocess.run([exe, pfad, "-", "-l", "deu", "--psm", "6"], capture_output=True,
                              text=True, encoding="utf-8", timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    finally:
        os.remove(pfad)


def _windows_ocr(bild: bytes) -> str:
    import asyncio
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage.streams import InMemoryRandomAccessStream, DataWriter

    async def lauf():
        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        writer.write_bytes(bild)
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)
        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        engine = None
        for sprache in ("de-CH", "de-DE", "de"):
            try:
                if OcrEngine.is_language_supported(Language(sprache)):
                    engine = OcrEngine.try_create_from_language(Language(sprache))
                    break
            except Exception:
                pass
        engine = engine or OcrEngine.try_create_from_user_profile_languages()
        res = await engine.recognize_async(bitmap)
        # Wörter selbst zu Zeilen zusammenfassen (Windows trennt Spalten oft in eigene Zeilen)
        woerter = []
        for line in res.lines:
            for w in line.words:
                b = w.bounding_rect
                woerter.append((b.y + b.height / 2, b.x, b.height, w.text))
        woerter.sort()
        zeilen = []
        for y, x, h, t in woerter:
            if zeilen and abs(zeilen[-1][0] - y) < h * 0.5:
                zeilen[-1][1].append((x, t))
            else:
                zeilen.append([y, [(x, t)]])
        return "\n".join(" ".join(t for _, t in sorted(ws)) for _, ws in zeilen)

    return asyncio.run(lauf())


# --------------------------------------------------------------------------- #
# Weitere Quellen hier ergänzen: Funktion(montag) -> QuellenErgebnis
# --------------------------------------------------------------------------- #
QUELLEN = [lade_berit, lade_gemsli]

_cache: dict = {}
_lock = threading.Lock()


def hole_alle(montag: dt.date, neu_laden=False) -> list[QuellenErgebnis]:
    with _lock:
        c = _cache.get(montag)
        if c and not neu_laden and time.time() - c[0] < CACHE_SEKUNDEN:
            return c[1]
    ergebnisse = []
    for f in QUELLEN:
        try:
            ergebnisse.append(f(montag))
        except Exception as e:  # eine kaputte Quelle soll die Seite nicht blockieren
            traceback.print_exc()
            name = f.__name__.replace("lade_", "")
            ergebnisse.append(QuellenErgebnis(name, name.capitalize(), "#777", "", eintraege=[],
                                              fehler=f"Fehler beim Laden: {e}"))
    with _lock:
        _cache[montag] = (time.time(), ergebnisse)
    return ergebnisse


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
CSS = """
:root{--bg:#f6f4ef;--card:#fff;--ink:#1f2421;--mut:#6b706c;--line:#e4e0d7;--today:#1f2421}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink)}
header{padding:28px 32px 12px;display:flex;flex-wrap:wrap;gap:12px 24px;align-items:baseline;justify-content:space-between}
h1{font-size:26px;margin:0;letter-spacing:-.01em}.sub{color:var(--mut)}
nav a{color:var(--ink);text-decoration:none;border:1px solid var(--line);background:var(--card);padding:6px 12px;border-radius:999px;margin-left:6px;font-size:14px}
nav a:hover{border-color:var(--ink)}
.legend{padding:0 32px 8px;display:flex;flex-wrap:wrap;gap:8px 20px;color:var(--mut);font-size:13px}
.legend span b{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px;padding:12px 32px 24px}
.day{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;min-height:120px}
.day.today{border:2px solid var(--today);box-shadow:0 6px 18px rgba(0,0,0,.07)}
.day.past{opacity:.55}
.day h2{font-size:16px;margin:0 0 2px;display:flex;justify-content:space-between}
.day h2 small{font-weight:500;color:var(--mut)}.badge{font-size:11px;background:var(--today);color:#fff;border-radius:999px;padding:2px 8px;margin-left:6px}
.src{margin-top:12px;padding-left:10px;border-left:3px solid var(--c)}
.src .n{font-size:12px;font-weight:600;color:var(--c);text-transform:uppercase;letter-spacing:.04em}
.dish{margin:6px 0}.dish .r{font-size:12px;color:var(--mut)}.dish .p{white-space:nowrap;color:var(--mut);font-size:13px}
.none{color:var(--mut);font-size:13px;margin-top:14px;font-style:italic}
.hits{display:flex;flex-wrap:wrap;gap:14px;padding:8px 32px 0}
.hit{flex:1 1 300px;max-width:560px;background:var(--card);border:1px solid var(--line);border-left:6px solid var(--c);border-radius:14px;padding:12px 16px}
.hit .n{font-size:12px;font-weight:600;color:var(--c);text-transform:uppercase;letter-spacing:.04em;display:flex;justify-content:space-between}
.hit .n span{color:var(--mut);font-weight:500;text-transform:none;letter-spacing:0}
.hit .g{font-size:17px;font-weight:600;margin-top:4px}.hit .p{color:var(--mut);font-size:13px}
.sources{padding:0 32px 40px;display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}
.s{background:var(--card);border:1px solid var(--line);border-top:4px solid var(--c);border-radius:14px;padding:14px 16px}
.s h3{margin:0 0 6px;font-size:16px}.s p{margin:4px 0;color:var(--mut);font-size:13px}.s a{color:var(--ink)}
.s .err{color:#a33}.s img{max-width:100%;border:1px solid var(--line);border-radius:8px;margin-top:8px}
"""


def render(montag: dt.date, quellen: list[QuellenErgebnis]) -> str:
    heute = dt.date.today()
    e = html.escape
    tage_mit_daten = {x.datum for q in quellen for x in q.eintraege}
    anzahl = 7 if any(dt.date.fromisoformat(d).weekday() >= 5 for d in tage_mit_daten if d) else 5

    karten = []
    for i in range(anzahl):
        tag = montag + dt.timedelta(days=i)
        klasse = "day" + (" today" if tag == heute else " past" if tag < heute else "")
        teile = []
        for q in quellen:
            items = [x for x in q.eintraege if x.datum == tag.isoformat()]
            if not items:
                continue
            gerichte = "".join(
                f'<div class="dish">{f"<div class=r>{e(x.rubrik)}</div>" if x.rubrik else ""}'
                f'{e(x.gericht)} {f"<span class=p>· {e(x.preis)}</span>" if x.preis else ""}</div>'
                for x in items)
            teile.append(f'<div class="src" style="--c:{q.farbe}"><div class="n">{e(q.name)}</div>{gerichte}</div>')
        inhalt = "".join(teile) or '<div class="none">Kein Angebot</div>'
        badge = '<span class="badge">heute</span>' if tag == heute else ""
        karten.append(f'<section class="{klasse}" id="{tag.isoformat()}"><h2><span>{WOCHENTAGE[i]}{badge}</span>'
                      f'<small>{tag:%d.%m.}</small></h2>{inhalt}</section>')

    qkarten = []
    for q in quellen:
        links = " · ".join(x for x in [
            f'<a href="{e(q.link)}" target="_blank">Website</a>' if q.link else "",
            f'<a href="{e(q.dokument)}" target="_blank">Menü-PDF</a>' if q.dokument else "",
            f'<a href="{e(q.bild)}" target="_blank">Menübild</a>' if q.bild else ""] if x)
        qkarten.append(
            f'<div class="s" style="--c:{q.farbe}"><h3>{e(q.name)}</h3>'
            + (f"<p>{e(q.info)}</p>" if q.info else "")
            + (f'<p class="err">{e(q.fehler)}</p>' if q.fehler else "")
            + f"<p>{links}</p>"
            + (f'<details><summary>Originalbild anzeigen</summary><img src="{e(q.bild)}" alt="Menü {e(q.name)}"></details>'
               if q.bild else "")
            + "</div>")

    wochen_felder = "".join(
        f'<div class="hit" style="--c:{q.farbe}"><div class="n">{e(q.name)} · {e(x.rubrik or "Wochenangebot")}'
        f'<span>jeden Tag</span></div><div class="g">{e(x.gericht)}</div>'
        f'{f"<div class=p>{e(x.preis)}</div>" if x.preis else ""}</div>'
        for q in quellen for x in (q.woche or []))
    sonntag = montag + dt.timedelta(days=6)
    vor, zur = montag + dt.timedelta(days=7), montag - dt.timedelta(days=7)
    legende = "".join(f'<span><b style="background:{q.farbe}"></b>{e(q.name)}</span>' for q in quellen)
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Wochenmenüs</title><style>{CSS}</style></head>
<body><header><div><h1>Mittagsmenüs der Woche</h1>
<div class="sub">{montag:%d.%m.} – {sonntag:%d.%m.%Y}</div></div>
<nav><a href="/?woche={zur.isoformat()}">← Vorwoche</a><a href="/">Diese Woche</a>
<a href="/?woche={vor.isoformat()}">Nächste →</a><a href="/?woche={montag.isoformat()}&neu=1">↻ Neu laden</a></nav></header>
<div class="legend">{legende}</div>
{f'<div class="hits">{wochen_felder}</div>' if wochen_felder else ""}
<main class="grid">{''.join(karten)}</main>
<div class="sources">{''.join(qkarten)}</div>
<script>document.querySelector('.today')?.scrollIntoView({{block:'center',behavior:'smooth'}})</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        try:
            basis = dt.date.fromisoformat(q["woche"][0]) if "woche" in q else dt.date.today()
        except ValueError:
            basis = dt.date.today()
        montag = basis - dt.timedelta(days=basis.weekday())
        if url.path not in ("/", "/api/menus"):
            self.send_error(404)
            return
        quellen = hole_alle(montag, neu_laden="neu" in q)
        if url.path == "/api/menus":
            body = json.dumps({"woche": montag.isoformat(), "quellen": [asdict(x) for x in quellen]},
                              ensure_ascii=False, indent=2, default=str).encode()
            ctype = "application/json; charset=utf-8"
        else:
            body = render(montag, quellen).encode()
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("[web]", fmt % args)


def main():
    ap = argparse.ArgumentParser(description="Weboberfläche für Wochenmenüs")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args()
    print(f"Wochenmenüs laufen auf http://localhost:{a.port}  (Beenden mit Strg+C)")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
