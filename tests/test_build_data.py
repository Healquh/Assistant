"""Tests für build_data.py: erzeugt menus.json mit dieser und nächster Woche."""
import datetime as dt
import json
from zoneinfo import ZoneInfo

import build_data
import quellen


def test_menus_json_nach_wochen_gefiltert(monkeypatch, tmp_path):
    heute = dt.datetime.now(ZoneInfo("Europe/Zurich")).date()
    montag = heute - dt.timedelta(days=heute.weekday())
    tage = [montag + dt.timedelta(days=d) for d in (-1, 0, 6, 7, 13, 14)]

    aufrufe = []

    def fake_hole_alle(m):
        aufrufe.append(m)
        r = quellen.QuellenErgebnis("test", "Test", "#000", "https://example.org")
        r.eintraege = [quellen.Eintrag(t.isoformat(), f"Gericht {t}") for t in tage]
        r.woche = [quellen.Eintrag("", "Wochenhit", "CHF 20.00", "Wochenhit")]
        return [r]

    ziel = tmp_path / "data" / "menus.json"
    monkeypatch.setattr(quellen, "hole_alle", fake_hole_alle)
    monkeypatch.setattr(build_data, "ZIEL", str(ziel))
    build_data.main()

    assert aufrufe == [montag, montag + dt.timedelta(days=7)]
    daten = json.loads(ziel.read_text(encoding="utf-8"))
    assert "aktualisiert" in daten
    w1, w2 = daten["wochen"]
    assert w1["montag"] == montag.isoformat()
    assert w2["montag"] == (montag + dt.timedelta(days=7)).isoformat()
    # nur Gerichte von Montag bis Sonntag der jeweiligen Woche
    assert [e["datum"] for e in w1["quellen"][0]["eintraege"]] == [tage[1].isoformat(), tage[2].isoformat()]
    assert [e["datum"] for e in w2["quellen"][0]["eintraege"]] == [tage[3].isoformat(), tage[4].isoformat()]
    # Wochenangebote bleiben erhalten
    assert w1["quellen"][0]["woche"][0]["gericht"] == "Wochenhit"


def test_bisherige_menues_bleiben_wenn_nichts_neues(monkeypatch, tmp_path):
    heute = dt.datetime.now(ZoneInfo("Europe/Zurich")).date()
    montag = (heute - dt.timedelta(days=heute.weekday())).isoformat()
    ziel = tmp_path / "menus.json"
    alt_gericht = {"datum": montag, "gericht": "Altes Menü", "preis": "", "rubrik": ""}
    ziel.write_text(json.dumps({"aktualisiert": "x", "wochen": [{"montag": montag, "quellen": [
        {"id": "test", "name": "Test", "farbe": "#000", "link": "", "info": "", "bild": "", "dokument": "",
         "eintraege": [alt_gericht], "woche": [], "fehler": ""}]}]}), encoding="utf-8")

    def fake_hole_alle(m):   # Seite nicht erreichbar
        return [quellen.QuellenErgebnis("test", "Test", "#000", "", fehler="Fehler beim Laden: Zeitüberschreitung")]

    monkeypatch.setattr(quellen, "hole_alle", fake_hole_alle)
    monkeypatch.setattr(build_data, "ZIEL", str(ziel))
    build_data.main()

    w1, w2 = json.loads(ziel.read_text(encoding="utf-8"))["wochen"]
    assert w1["quellen"][0]["eintraege"] == [alt_gericht]    # behalten
    assert w1["quellen"][0]["fehler"] == ""
    assert "Zeitüberschreitung" in w1["quellen"][0]["hinweis"]   # in der App sichtbar
    assert w2["quellen"][0]["eintraege"] == []                # nächste Woche: nichts Altes vorhanden
    assert w2["quellen"][0]["fehler"].startswith("Fehler beim Laden")


def test_kaputte_alte_datei_stoert_nicht(monkeypatch, tmp_path):
    ziel = tmp_path / "menus.json"
    ziel.write_text("{kein json", encoding="utf-8")
    monkeypatch.setattr(build_data, "ZIEL", str(ziel))
    assert build_data.alte_daten() == {}
