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
import quellen  # noqa: E402

ZIEL = os.path.join(os.path.dirname(__file__), "..", "site", "data", "menus.json")


def alte_daten() -> dict:
    """Bisherige menus.json als {(montag, quellen-id): quelle}; leer, wenn nicht vorhanden/lesbar."""
    try:
        with open(ZIEL, encoding="utf-8") as f:
            alt = json.load(f)
        return {(w["montag"], q["id"]): q for w in alt["wochen"] for q in w["quellen"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def main():
    jetzt = dt.datetime.now(ZoneInfo("Europe/Zurich"))
    heute = jetzt.date()
    montag = heute - dt.timedelta(days=heute.weekday())
    alt = alte_daten()
    wochen = []
    for m in (montag, montag + dt.timedelta(days=7)):
        ergebnisse = quellen.hole_alle(m)   # Seiten/Bilder werden pro Lauf nur einmal geladen (Cache)
        bis = (m + dt.timedelta(days=6)).isoformat()
        daten = []
        for q in ergebnisse:
            d = asdict(q)
            d["eintraege"] = [e for e in d["eintraege"] if m.isoformat() <= e["datum"] <= bis]   # nur diese Woche
            # Nichts gefunden (Seite nicht erreichbar, Menü kurz weg …)? Dann bisherige Menüs dieser Woche behalten.
            vorher = alt.get((m.isoformat(), d["id"]))
            if not d["eintraege"] and not d["woche"] and vorher and (vorher.get("eintraege") or vorher.get("woche")):
                print(f"{m}  {d['name']:16} nichts Neues ({d['fehler'] or 'leer'}) – bisherige Menüs behalten")
                grund = d["fehler"]
                d = dict(vorher)
                if grund:   # in der App sichtbar: Menü ist vom letzten erfolgreichen Abruf
                    d["hinweis"] = f"Konnte nicht aktualisiert werden ({grund}) – angezeigt wird der letzte bekannte Stand."
            else:
                d.pop("hinweis", None)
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
