"""Tests für kapo.py: RSS der Kantonspolizei -> kapo.json."""
import json

import kapo

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>News Kantonspolizei</title>
 <item>
  <title>Rapperswil-Jona: Brand auf Balkon</title>
  <link>https://www.sg.ch/news/sgch_kantonspolizei/2026/12/rapperswil-jona--brand-auf-balkon.html</link>
  <description><![CDATA[<div class="t"><strong><p>Am frühen Donnerstagmorgen ist ein Brand ausgebrochen.
   <div class="newsbild"><img src="https://www.sg.ch/bild/balkon.jpg" class="textbild"></div>
   <p>Weitere Details …</p></div>]]></description>
  <pubDate>Thu, 10 Dec 2026 09:37:00 +0100</pubDate>
 </item>
 <item>
  <title>Uznach: Fahrzeugbrand</title>
  <link>https://www.sg.ch/news/sgch_kantonspolizei/2026/12/uznach--fahrzeugbrand.html</link>
  <description><![CDATA[<div class="t"><strong><p>Ein Auto ist in Brand geraten &amp; wurde gelöscht.</p></strong></div>]]></description>
  <pubDate>Thu, 10 Dec 2026 09:39:00 +0100</pubDate>
 </item>
 <item>
  <title>Unsicherer Link</title>
  <link>http://example.org/x</link>
  <pubDate>Thu, 10 Dec 2026 10:00:00 +0100</pubDate>
 </item>
</channel></rss>"""


def test_meldungen_aus_rss():
    m = kapo.meldungen(RSS)
    # neueste zuerst, nur https-Links
    assert [x["titel"] for x in m] == ["Uznach: Fahrzeugbrand", "Rapperswil-Jona: Brand auf Balkon"]
    assert m[0]["zeit"] == "2026-12-10T09:39:00+01:00"
    assert m[0]["lead"] == "Ein Auto ist in Brand geraten & wurde gelöscht."
    assert m[0]["bild"] == ""
    # Kurztext endet vor dem Bild, auch wenn </strong> fehlt
    assert m[1]["lead"] == "Am frühen Donnerstagmorgen ist ein Brand ausgebrochen."
    assert m[1]["bild"] == "https://www.sg.ch/bild/balkon.jpg"


class _Antwort:
    status_code = 200

    def __init__(self, text):
        self.text = text


def test_main_schreibt_json(monkeypatch, tmp_path):
    ziel = tmp_path / "kapo.json"
    monkeypatch.setattr(kapo, "ZIEL", str(ziel))
    monkeypatch.setattr(kapo.netz, "hole", lambda *a, **k: _Antwort(RSS))
    assert kapo.main() == 0
    daten = json.loads(ziel.read_text(encoding="utf-8"))
    assert len(daten["meldungen"]) == 2 and "aktualisiert" in daten


def test_main_behaelt_alte_datei_bei_fehler(monkeypatch, tmp_path):
    ziel = tmp_path / "kapo.json"
    ziel.write_text('{"meldungen": [{"titel": "alt"}]}', encoding="utf-8")
    monkeypatch.setattr(kapo, "ZIEL", str(ziel))

    def kaputt(*a, **k):
        raise kapo.netz.requests.ConnectionError("weg")

    monkeypatch.setattr(kapo.netz, "hole", kaputt)
    assert kapo.main() == 0
    assert json.loads(ziel.read_text(encoding="utf-8"))["meldungen"][0]["titel"] == "alt"


def test_main_uebernimmt_veroeffentlichte_datei_wenn_keine_lokale(monkeypatch, tmp_path):
    # im GitHub-Runner fehlt kapo.json (nicht im Repository): sonst wäre sie nach dem Deploy weg
    ziel = tmp_path / "data" / "kapo.json"
    monkeypatch.setattr(kapo, "ZIEL", str(ziel))

    class _Json:
        def raise_for_status(self): pass
        def json(self): return {"aktualisiert": "x", "meldungen": [{"titel": "live"}]}

    def hole(url, *a, **k):
        if url == kapo.FEED:
            raise kapo.netz.requests.ConnectionError("weg")
        return _Json()

    monkeypatch.setattr(kapo.netz, "hole", hole)
    assert kapo.main() == 0
    assert json.loads(ziel.read_text(encoding="utf-8"))["meldungen"][0]["titel"] == "live"
