#!/usr/bin/env python3
"""
Medienmitteilungen der Kantonspolizei St.Gallen -> site/data/kapo.json

sg.ch bietet einen RSS-Feed, erlaubt dem Browser aber keinen direkten Abruf (kein CORS).
Darum holt GitHub den Feed (stündlich) und legt ihn als JSON neben die App.
Schlägt der Abruf fehl, bleibt die bisherige Datei unverändert. Im GitHub-Runner gibt es keine bisherige
Datei (nicht im Repository) – dann wird die aktuell veröffentlichte geholt, sonst fehlte sie nach dem Deploy.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(__file__))
import netz  # noqa: E402

FEED = "https://www.sg.ch/sicherheit/kantonspolizei/_jcr_content/NewsPar.RssFeed.qualident__item0.rdf"
ZIEL = os.path.join(os.path.dirname(__file__), "..", "site", "data", "kapo.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (assistant-news-reader)"}
ANZAHL = 20
VEROEFFENTLICHT = "https://healquh.github.io/Assistant/data/kapo.json"


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).replace("\u200b", "").strip()


def meldungen(xml_text: str) -> list[dict]:
    """RSS-Text -> [{titel, link, zeit (ISO), lead, bild}] (neueste zuerst)."""
    liste = []
    for item in ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text).iter("item"):
        beschr = item.findtext("description") or ""
        lead = re.search(r"<strong>(.*?)(?:</strong>|<div|$)", beschr, re.S)
        bild = re.search(r'<img[^>]+src="(https://[^"]+)"', beschr)
        try:
            zeit = email.utils.parsedate_to_datetime(item.findtext("pubDate") or "").isoformat()
        except (TypeError, ValueError):
            zeit = ""
        link = (item.findtext("link") or "").strip()
        titel = _text(item.findtext("title") or "")
        if not titel or not link.startswith("https://"):
            continue
        liste.append({"titel": titel, "link": link, "zeit": zeit,
                      "lead": _text(lead.group(1)) if lead else "", "bild": bild.group(1) if bild else ""})
    liste.sort(key=lambda m: m["zeit"], reverse=True)
    return liste[:ANZAHL]


def _veroeffentlichte_behalten() -> None:
    """Die live veröffentlichte Datei übernehmen, damit der nächste Deploy sie nicht löscht."""
    try:
        antwort = netz.hole(VEROEFFENTLICHT, HEADERS, 30)
        antwort.raise_for_status()
        daten = antwort.json()
        if not daten.get("meldungen"):
            raise ValueError("leer")
    except Exception as e:
        print(f"::warning::Auch die veröffentlichte Datei ist nicht abrufbar: {type(e).__name__}: {e}")
        return
    os.makedirs(os.path.dirname(ZIEL), exist_ok=True)
    with open(ZIEL, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    print("Bisher veröffentlichte Meldungen übernommen")


def main() -> int:
    try:
        liste = meldungen(netz.hole(FEED, HEADERS, 30).text)
        if not liste:
            raise ValueError("Feed enthält keine Meldungen")
    except Exception as e:      # bisherige Datei behalten, Fehler im Protokoll sichtbar
        print(f"::warning::Kantonspolizei-Meldungen nicht aktualisiert: {type(e).__name__}: {e}")
        if not os.path.exists(ZIEL):
            _veroeffentlichte_behalten()
        return 0
    os.makedirs(os.path.dirname(ZIEL), exist_ok=True)
    with open(ZIEL, "w", encoding="utf-8") as f:
        json.dump({"aktualisiert": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                   "meldungen": liste}, f, ensure_ascii=False, indent=1)
    print(f"{len(liste)} Meldungen der Kantonspolizei geschrieben, neueste: {liste[0]['titel']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
