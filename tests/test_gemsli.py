"""Tests für das Gemsli-Menü (Texterkennung des Menübilds) in quellen.py."""
import datetime as dt

import pytest
import requests

import quellen

MONTAG = dt.date(2026, 11, 30)

OCR_TEXT = """\
Mittagsmenü Take Away
Fr. 99.00
Mo 30. November Siedwurst, Kartoffelsalat
Fr. 16.50
Di l. Dezember Älplermagronen mit
Apfelmus
Fr. l5,5O
Mi 2. Dezember Rinds-
Geschnetzeltes , Reis
CHF 19.50
Do 31. November Fischknusperli
"""


def test_ziffern_korrigiert_texterkennung():
    assert quellen._ziffern("l5,5O") == "15,50"
    assert quellen._ziffern("I2") == "12"


def test_kuerzen_vegi():
    assert quellen._kuerzen("Vegetarische Variante: Gemüsecurry") == "Vegi: Gemüsecurry"
    assert quellen._kuerzen("vegetarische variante Risotto") == "Vegi: Risotto"
    assert quellen._kuerzen("Rindsbraten") == "Rindsbraten"


def test_gemsli_lesen_tage_und_preise():
    e = quellen._gemsli_lesen(OCR_TEXT, MONTAG)
    assert [x.datum for x in e] == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]
    assert e[0].gericht == "Siedwurst, Kartoffelsalat"
    assert e[0].preis == "CHF 16.50"
    # Folgezeile wird angehängt, OCR-Ziffern (l, O) werden korrigiert
    assert e[1].gericht == "Älplermagronen mit Apfelmus"
    assert e[1].preis == "CHF 15.50"
    # Silbentrennung und Leerzeichen vor Komma werden bereinigt
    assert e[2].gericht == "Rinds-Geschnetzeltes, Reis"
    assert e[2].preis == "CHF 19.50"
    assert all(x.rubrik == "Mittagsmenü" for x in e)


def test_gemsli_lesen_ungueltiges_datum_nimmt_wochentag():
    # "31. November" gibt es nicht -> Datum aus dem Wochentag (Do = Montag + 3)
    e = quellen._gemsli_lesen(OCR_TEXT, MONTAG)
    assert e[3].gericht == "Fischknusperli"
    assert e[3].datum == "2026-12-03"
    assert e[3].preis == ""


def test_gemsli_lesen_jahreswechsel():
    text = "Mo 28. Dezember Raclette\nFr. 18.00\nFr l. Januar Fondue\nFr. 22.00\n"
    e = quellen._gemsli_lesen(text, dt.date(2026, 12, 28))
    assert [x.datum for x in e] == ["2026-12-28", "2027-01-01"]


def test_gemsli_lesen_mediaevalziffern_als_buchstaben():
    # Woche 7.12.: "11." in Mediävalziffern liest die Texterkennung z. B. als "ii.", "ıı," oder "u."
    for freitag in ("Fr ii. Dezember", "Fr ıı, Dezember", "Fr u. Dezember", "Fr 1i.Dezember", "Fr 1. Dezember"):
        text = ("Mo 7. Dezember geschnetzeltes Schweinefleisch,\nSpätzli, Gemüse\nFr. 14.50\n"
                "Do 1o. Dezember Cordonbleu (Schwein),\nPommes Frites, Gemüse\nFr. 14.50\n"
                f"{freitag} Pastetli gefüllt mit Brätchügeli,\nGemüse\nFr. 14.5o\n")
        e = quellen._gemsli_lesen(text, dt.date(2026, 12, 7))
        assert [x.datum for x in e] == ["2026-12-07", "2026-12-10", "2026-12-11"], freitag
        assert e[2].gericht == "Pastetli gefüllt mit Brätchügeli, Gemüse"
        assert e[2].preis == "CHF 14.50"


def test_gemsli_lesen_woche_aus_sicheren_tagen():
    # Bild der Vorwoche, gesucht wird 7.12.: Datum folgt dem Bild, nicht der gesuchten Woche
    text = "Mo 30. November A\nFr. 14.50\nFr u. Dezember B\nFr. 14.50\n"
    e = quellen._gemsli_lesen(text, dt.date(2026, 12, 7))
    assert [x.datum for x in e] == ["2026-11-30", "2026-12-04"]


def test_gemsli_lesen_leerer_text():
    assert quellen._gemsli_lesen("", MONTAG) == []


def test_gemsli_bilder_sortiert_und_gefiltert(monkeypatch):
    seite = """
      <img src="https://gemsli-teufen.ch/wp-content/uploads/2026/11/menu-1024x768.jpg">
      <img class="gross" src="/wp-content/uploads/2026/12/Wochenmenu.png">
      <img src="/wp-content/uploads/2025/01/logo.png">
      <img src="https://andere-seite.ch/bild.jpg">
      <img src="/wp-content/uploads/2026/12/Wochenmenu.png">
    """

    class Antwort:
        text = seite

    monkeypatch.setattr(quellen.netz.requests, "get", lambda *a, **k: Antwort())
    quellen._gemsli_bilder.cache_clear()
    try:
        assert quellen._gemsli_bilder() == (
            "https://gemsli-teufen.ch/wp-content/uploads/2026/12/Wochenmenu.png",
            "https://gemsli-teufen.ch/wp-content/uploads/2026/11/menu.jpg",
        )
    finally:
        quellen._gemsli_bilder.cache_clear()


def test_gemsli_bilder_neuer_versuch_wenn_seite_ohne_bild(monkeypatch):
    # erster Abruf: Seite ohne Menübild (nur Logo), zweiter Abruf: Bild wieder da
    antworten = ['<img src="/wp-content/uploads/2024/01/Gemsli_logo.png">',
                 '<img src="/wp-content/uploads/2026/12/Wochenmenu.png">']
    pausen = []

    class Antwort:
        def __init__(self, text):
            self.text, self.status_code = text, 200

    monkeypatch.setattr(quellen.netz.requests, "get", lambda *a, **k: Antwort(antworten.pop(0)))
    monkeypatch.setattr(quellen.netz.time, "sleep", pausen.append)
    quellen._gemsli_bilder.cache_clear()
    try:
        assert quellen._gemsli_bilder() == ("https://gemsli-teufen.ch/wp-content/uploads/2026/12/Wochenmenu.png",)
        assert pausen == [quellen.netz.PAUSEN[0]]
    finally:
        quellen._gemsli_bilder.cache_clear()


def test_gemsli_bilder_bleibt_leer_nach_allen_versuchen(monkeypatch):
    aufrufe = []

    class Antwort:
        text, status_code = "<p>keine Bilder</p>", 200

    monkeypatch.setattr(quellen.netz.requests, "get", lambda *a, **k: aufrufe.append(1) or Antwort())
    monkeypatch.setattr(quellen.netz.time, "sleep", lambda s: None)
    quellen._gemsli_bilder.cache_clear()
    try:
        assert quellen._gemsli_bilder() == ()
        assert len(aufrufe) == len(quellen.netz.PAUSEN) + 1
    finally:
        quellen._gemsli_bilder.cache_clear()


def test_lade_gemsli_mit_texterkennung(monkeypatch):
    monkeypatch.setattr(quellen, "_gemsli_bilder", lambda: ("leer.png", "menu.png"))
    monkeypatch.setattr(quellen.shutil, "which", lambda name: "tesseract")
    monkeypatch.setattr(quellen, "_ocr", lambda url: OCR_TEXT if url == "menu.png" else "nichts lesbar")
    r = quellen.lade_gemsli(MONTAG)
    assert r.fehler == ""
    assert r.bild == "menu.png"          # das Bild, das tatsächlich gelesen werden konnte
    assert len(r.eintraege) == 4


def test_lade_gemsli_bild_anderer_woche_wird_nicht_gezeigt(monkeypatch):
    # Bild zeigt die Woche ab 30.11. – gesucht ist die Woche ab 7.12.
    monkeypatch.setattr(quellen, "_gemsli_bilder", lambda: ("menu.png",))
    monkeypatch.setattr(quellen.shutil, "which", lambda name: "tesseract")
    monkeypatch.setattr(quellen, "_ocr", lambda url: OCR_TEXT)
    r = quellen.lade_gemsli(dt.date(2026, 12, 7))
    assert r.eintraege == []
    assert r.bild == ""
    assert r.fehler == "Für diese Woche ist noch kein Menü online."


def test_lade_gemsli_nimmt_bild_der_richtigen_woche(monkeypatch):
    naechste = "Mo 7. Dezember Pizza\nFr. 15.00\nDi 8. Dezember Lasagne\nFr. 15.00\n"
    monkeypatch.setattr(quellen, "_gemsli_bilder", lambda: ("alt.png", "neu.png"))
    monkeypatch.setattr(quellen.shutil, "which", lambda name: "tesseract")
    monkeypatch.setattr(quellen, "_ocr", lambda url: OCR_TEXT if url == "alt.png" else naechste)
    r = quellen.lade_gemsli(dt.date(2026, 12, 7))
    assert r.bild == "neu.png"
    assert [e.datum for e in r.eintraege] == ["2026-12-07", "2026-12-08"]


def test_passt_zur_woche_mehrheit():
    E = quellen.Eintrag
    montag = dt.date(2026, 12, 7)
    # ein unlesbares Datum (fällt auf die gesuchte Woche) reicht nicht für ein altes Bild
    assert not quellen._passt_zur_woche([E("2026-11-30", "a"), E("2026-12-01", "b"), E("2026-12-10", "c")], montag)
    assert quellen._passt_zur_woche([E("2026-12-07", "a"), E("2026-12-08", "b"), E("2026-11-30", "c")], montag)


def test_lade_gemsli_ohne_texterkennung(monkeypatch):
    monkeypatch.setattr(quellen, "_gemsli_bilder", lambda: ("menu.png",))
    monkeypatch.setattr(quellen.shutil, "which", lambda name: None)
    r = quellen.lade_gemsli(MONTAG)
    assert r.bild == "menu.png"
    assert r.eintraege == []
    assert "Texterkennung" in r.fehler


def test_lade_gemsli_ohne_bild(monkeypatch):
    monkeypatch.setattr(quellen, "_gemsli_bilder", lambda: ())
    r = quellen.lade_gemsli(MONTAG)
    assert r.fehler == "Kein Menübild gefunden"


def test_gemsli_ohne_lesbares_datum_passt_zu_keiner_woche():
    # kein einziges Datum passt zum Wochentag (z. B. Vorwochen-Bild, Zahlen als Buchstaben gelesen):
    # die Tage fallen auf die gesuchte Woche, dürfen aber nicht als aktuelles Menü gelten
    text = "Mo ii. Dezember Siedwurst\nFr. 16.50\nDi ıı. Dezember Fondue\nFr. 18.00\n"
    e = quellen._gemsli_lesen(text, MONTAG)
    assert len(e) == 2 and not e.sicher
    assert not quellen._passt_zur_woche(e, MONTAG)
    assert quellen._passt_zur_woche(quellen._gemsli_lesen(OCR_TEXT, MONTAG), MONTAG)


def test_gemsli_notiz_kein_menue():
    text = "In der Weihnachtswoche können wir keine Mittagsmenü anbieten.\n\nHerzlichen Dank fürs Verständnis.|\n"
    assert quellen._gemsli_notiz(text) == "In der Weihnachtswoche können wir keine Mittagsmenü anbieten."
    assert quellen._gemsli_notiz(OCR_TEXT) == ""


def test_hole_mit_umweg_bei_verbindungsfehler(monkeypatch):
    aufgerufen = []

    class Antwort:
        status_code = 200
        text = "über Umweg"

    def get(url, **k):
        aufgerufen.append(url)
        if "gemsli-teufen.ch/essen" in url and not url.startswith("https://r.jina.ai/"):
            raise quellen.netz.requests.ConnectionError("Network is unreachable")
        return Antwort()

    monkeypatch.setattr(quellen.netz.requests, "get", get)
    r = quellen.netz.hole_mit_umweg(quellen.GEMSLI_SEITE, quellen.GEMSLI_SEITE_UMWEG)
    assert r.text == "über Umweg"
    assert aufgerufen == [quellen.GEMSLI_SEITE, quellen.GEMSLI_SEITE_UMWEG]


def test_gemsli_lesen_ausgeschriebene_wochentage_ohne_preis():
    # Festtagswoche ab 28.12.2026: ganze Tagesnamen, keine Preise, nur zwei Tage
    text = ("Montag 28. Dezember Salat\nSchweinsschnitzel,\nRahmsauce, Nudeln,\nGemüse\n\n"
            "Donnerstag 31. Dezember Salat\nSchweinsschnitzel paniert,\nPommes Frites, Gemüse\n")
    e = quellen._gemsli_lesen(text, dt.date(2026, 12, 28))
    assert e.sicher
    assert [(x.datum, x.gericht, x.preis) for x in e] == [
        ("2026-12-28", "Salat, Schweinsschnitzel, Rahmsauce, Nudeln, Gemüse", ""),
        ("2026-12-31", "Salat, Schweinsschnitzel paniert, Pommes Frites, Gemüse", "")]


def test_gemsli_abgewiesen_ist_kein_fehlendes_bild(monkeypatch):
    aufrufe = []

    class Antwort:
        text, status_code = "403 Forbidden", 403

    monkeypatch.setattr(quellen.netz.requests, "get", lambda *a, **k: aufrufe.append(1) or Antwort())
    quellen._gemsli_bilder.cache_clear()
    with pytest.raises(requests.HTTPError):
        quellen._gemsli_bilder()
    assert len(aufrufe) == 1
