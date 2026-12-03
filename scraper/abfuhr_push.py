#!/usr/bin/env python3
"""
Schickt am Vorabend eine Push-Meldung, wenn am nächsten Tag Kehricht, Papier oder Karton abgeholt wird.
Versand über ntfy (https://ntfy.sh, kostenlose App für Android/iOS).

Umgebungsvariablen (auf GitHub hinterlegt):
  NTFY_TOPIC   geheimer Kanalname, den du in der ntfy-App abonnierst (Pflicht, Secret)
  ABFALL_STRASSE  Strasse für das Abfuhrgebiet (optional, Variable; Standard: Guggeienhof)
  TEST=1       sendet in jedem Fall eine Meldung mit der nächsten Abfuhr (zum Ausprobieren)
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Zurich")
API = "https://daten.stadt.sg.ch/api/explore/v2.1/catalog/datasets/abfuhrdaten-stadt-stgallen/records"
ARTEN = ["Kehricht", "Papier", "Karton"]
SYMBOL = {"Kehricht": "wastebasket", "Papier": "newspaper", "Karton": "package"}


def abfuhren(strasse: str, ab: dt.datetime, limit=30):
    where = (f'strasse="{strasse}" and zeit>="{ab.astimezone(dt.timezone.utc).isoformat()}" '
             f'and sammlung in ({",".join(chr(34) + a + chr(34) for a in ARTEN)})')
    url = API + "?" + urllib.parse.urlencode({"select": "sammlung,zeit", "where": where,
                                              "order_by": "zeit", "limit": limit})
    with urllib.request.urlopen(url, timeout=30) as r:
        daten = json.load(r)
    # "zeit" ist der Abholzeitpunkt (z. B. 07:00 Uhr); "datum" ist im Datensatz um einen Tag verschoben
    return [(x["sammlung"], dt.datetime.fromisoformat(x["zeit"]).astimezone(TZ)) for x in daten["results"]]


def senden(topic: str, titel: str, text: str, tags: list[str]):
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=text.encode("utf-8"), method="POST",
                                 headers={"Title": titel.encode("utf-8"), "Tags": ",".join(tags),
                                          "Priority": "high"})
    urllib.request.urlopen(req, timeout=30).read()


def main():
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        sys.exit("NTFY_TOPIC fehlt (GitHub-Secret anlegen).")
    strasse = os.environ.get("ABFALL_STRASSE") or "Guggeienhof"
    test = os.environ.get("TEST") == "1"

    jetzt = dt.datetime.now(TZ)
    morgen = (jetzt + dt.timedelta(days=1)).date()
    liste = abfuhren(strasse, jetzt.replace(hour=0, minute=0, second=0, microsecond=0))
    morgen_arten = [a for a, z in liste if z.date() == morgen]

    if morgen_arten:
        titel = "Morgen: " + " & ".join(morgen_arten)
        text = f"{morgen:%d.%m.} – bis 07:00 Uhr bereitstellen."
        senden(topic, titel, text, [SYMBOL[a] for a in morgen_arten])
        print("Gesendet:", titel)
    elif test:
        naechste = {}
        for a, z in liste:
            naechste.setdefault(a, z)
        text = "\n".join(f"{a}: {z:%a %d.%m.}" for a, z in naechste.items()) or "Keine Termine gefunden."
        senden(topic, "Test: Abfuhr-Erinnerung funktioniert", text, ["white_check_mark"])
        print("Testmeldung gesendet.")
    else:
        print(f"Morgen ({morgen}) keine Abfuhr – nichts gesendet.")


if __name__ == "__main__":
    main()
