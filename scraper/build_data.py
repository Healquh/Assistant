#!/usr/bin/env python3
"""
Erzeugt site/data/menus.json für die Web-App (diese und nächste Woche).
Wird von GitHub Actions nach Zeitplan ausgeführt; lokal:  python scraper/build_data.py
"""
import datetime as dt
import json
import os
import sys
from dataclasses import asdict
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))
import menu_web  # noqa: E402

ZIEL = os.path.join(os.path.dirname(__file__), "..", "site", "data", "menus.json")


def main():
    jetzt = dt.datetime.now(ZoneInfo("Europe/Zurich"))
    heute = jetzt.date()
    montag = heute - dt.timedelta(days=heute.weekday())
    wochen = []
    for m in (montag, montag + dt.timedelta(days=7)):
        quellen = menu_web.hole_alle(m, neu_laden=True)
        bis = (m + dt.timedelta(days=6)).isoformat()
        daten = []
        for q in quellen:
            d = asdict(q)
            # nur Einträge dieser Woche
            d["eintraege"] = [e for e in d["eintraege"] or [] if m.isoformat() <= e["datum"] <= bis]
            d["woche"] = d["woche"] or []
            daten.append(d)
        wochen.append({"montag": m.isoformat(), "quellen": daten})
        for q in daten:
            print(f"{m}  {q['name']:16} {len(q['eintraege']):2} Gerichte  {q['fehler']}")

    os.makedirs(os.path.dirname(ZIEL), exist_ok=True)
    with open(ZIEL, "w", encoding="utf-8") as f:
        json.dump({"aktualisiert": jetzt.isoformat(timespec="minutes"), "wochen": wochen},
                  f, ensure_ascii=False, indent=1)
    print("geschrieben:", os.path.abspath(ZIEL))


if __name__ == "__main__":
    main()
