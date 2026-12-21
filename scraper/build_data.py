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


def alte_daten() -> tuple[dict, str]:
    """Bisherige menus.json als ({(montag, quellen-id): quelle}, aktualisiert); leer, wenn nicht vorhanden/lesbar."""
    try:
        with open(ZIEL, encoding="utf-8") as f:
            alt = json.load(f)
        return {(w["montag"], q["id"]): q for w in alt["wochen"] for q in w["quellen"]}, str(alt.get("aktualisiert", ""))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}, ""


WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def stand_text(iso: str, heute: dt.date | None = None) -> str:
    """"2026-12-07T08:45+01:00" -> "Mo 07.12. 08:45", vom selben Tag nur "08:45" (unlesbar: "")."""
    try:
        t = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if t.date() == heute:
        return f"{t:%H:%M}"
    return f"{WOCHENTAGE[t.weekday()]} {t:%d.%m.} {t:%H:%M}"


def main():
    jetzt = dt.datetime.now(ZoneInfo("Europe/Zurich"))
    heute = jetzt.date()
    montag = heute - dt.timedelta(days=heute.weekday())
    alt, alt_stand = alte_daten()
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
            if not d["eintraege"] and not d["woche"] and not d.get("notiz") and vorher and (vorher.get("eintraege") or vorher.get("woche")):
                print(f"{m}  {d['name']:16} nichts Neues ({d['fehler'] or 'leer'}) – bisherige Menüs behalten")
                grund, details = d["fehler"], d["details"]
                d = dict(vorher)
                d.setdefault("stand", alt_stand)
                d.pop("hinweis", None)
                d["details"] = ""
                if grund:   # in der App sichtbar: Menü ist vom letzten erfolgreichen Abruf
                    # kurz (einzeilig in der App): "Website nicht erreichbar · Stand Mo 07.12. 08:45"
                    stand = stand_text(d['stand'], heute)
                    d["hinweis"] = f"{grund.rstrip('.')} · " + (f"Stand {stand}" if stand else "alter Stand")
                    d["details"] = details
            else:
                d.pop("hinweis", None)
                d["stand"] = jetzt.isoformat(timespec="minutes")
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
