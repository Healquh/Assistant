"""Tests für die Abfuhr-Erinnerung (abfuhr_push.py) – ohne Internet und ohne echten Push."""
import datetime as dt
import io
import json
import urllib.parse

import pytest

import abfuhr_push as ap

TZ = ap.TZ


def _morgen_um_7():
    morgen = dt.datetime.now(TZ).date() + dt.timedelta(days=1)
    return dt.datetime.combine(morgen, dt.time(7, 0), TZ)


@pytest.fixture
def gesendet(monkeypatch):
    """Ersetzt den Versand: sammelt die Meldungen statt sie an ntfy zu schicken."""
    meldungen = []
    monkeypatch.setattr(ap, "senden", lambda topic, titel, text, tags: meldungen.append(
        {"topic": topic, "titel": titel, "text": text, "tags": tags}))
    monkeypatch.setenv("NTFY_TOPIC", "test-kanal")
    monkeypatch.delenv("TEST", raising=False)
    monkeypatch.delenv("ABFALL_STRASSE", raising=False)
    return meldungen


def test_abfuhren_fragt_open_data_richtig_ab(monkeypatch):
    aufgerufen = {}
    antwort = {"results": [{"sammlung": "Papier", "zeit": "2026-12-04T06:00:00+00:00"}]}

    def fake_urlopen(url, timeout):
        aufgerufen["url"] = url
        return io.BytesIO(json.dumps(antwort).encode())

    monkeypatch.setattr(ap.urllib.request, "urlopen", fake_urlopen)
    ab = dt.datetime(2026, 12, 3, 0, 0, tzinfo=TZ)
    liste = ap.abfuhren("Guggeienhof", ab)

    # "zeit" kommt in UTC und wird in Schweizer Zeit umgerechnet (06:00 UTC = 07:00 im Winter)
    assert liste == [("Papier", dt.datetime(2026, 12, 4, 7, 0, tzinfo=TZ))]
    where = urllib.parse.parse_qs(urllib.parse.urlparse(aufgerufen["url"]).query)["where"][0]
    assert 'strasse="Guggeienhof"' in where
    assert 'sammlung in ("Kehricht","Papier","Karton")' in where
    assert 'zeit>="2026-12-02T23:00:00+00:00"' in where


def test_push_wenn_morgen_abfuhr(monkeypatch, gesendet):
    morgen = _morgen_um_7()
    monkeypatch.setattr(ap, "abfuhren", lambda strasse, ab: [
        ("Kehricht", morgen), ("Papier", morgen), ("Karton", morgen + dt.timedelta(days=6))])
    ap.main()
    assert len(gesendet) == 1
    m = gesendet[0]
    assert m["topic"] == "test-kanal"
    assert m["titel"] == "Morgen: Kehricht & Papier"
    assert m["text"] == f"{morgen:%d.%m.} – bis 07:00 Uhr bereitstellen."
    assert m["tags"] == ["wastebasket", "newspaper"]


def test_kein_push_ohne_abfuhr(monkeypatch, gesendet):
    spaeter = _morgen_um_7() + dt.timedelta(days=3)
    monkeypatch.setattr(ap, "abfuhren", lambda strasse, ab: [("Karton", spaeter)])
    ap.main()
    assert gesendet == []


def test_testmeldung(monkeypatch, gesendet):
    spaeter = _morgen_um_7() + dt.timedelta(days=3)
    monkeypatch.setattr(ap, "abfuhren", lambda strasse, ab: [
        ("Karton", spaeter), ("Karton", spaeter + dt.timedelta(days=14)), ("Papier", spaeter)])
    monkeypatch.setenv("TEST", "1")
    ap.main()
    assert len(gesendet) == 1
    assert gesendet[0]["titel"] == "Test: Abfuhr-Erinnerung funktioniert"
    # pro Art nur der nächste Termin
    assert gesendet[0]["text"].count("Karton:") == 1
    assert "Papier:" in gesendet[0]["text"]


def test_strasse_aus_umgebung(monkeypatch, gesendet):
    strassen = []
    monkeypatch.setattr(ap, "abfuhren", lambda strasse, ab: strassen.append(strasse) or [])
    monkeypatch.setenv("ABFALL_STRASSE", "Musterweg")
    ap.main()
    assert strassen == ["Musterweg"]


def test_ohne_kanal_abbruch(monkeypatch):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    with pytest.raises(SystemExit):
        ap.main()
