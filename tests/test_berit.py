"""Tests für das Berit-Menü (berit_menu.py und lade_berit in quellen.py)."""
import datetime as dt

import berit_menu as bm
import quellen


# --------------------------------------------------------------------------- #
# Hilfsfunktionen
# --------------------------------------------------------------------------- #
def test_datum_aus_titel():
    assert bm._datum_aus_titel("Wochenmenü 30.11.26") == dt.date(2026, 11, 30)
    assert bm._datum_aus_titel("Wochenmenü 7.12.2026") == dt.date(2026, 12, 7)
    assert bm._datum_aus_titel("Speisekarte") is None
    assert bm._datum_aus_titel("Wochenmenü 31.02.26") is None


def test_preis_norm():
    assert bm._preis_norm("CHF 18.50") == "CHF 18.50"
    assert bm._preis_norm("Fr. 9,00") == "CHF 9.00"
    assert bm._preis_norm("18.-") == "CHF 18.–"


def test_ist_wochenmenu():
    assert bm.Menukarte("Wochenmenü 30.11.26", "u", None).ist_wochenmenu
    assert not bm.Menukarte("Getränkekarte", "u", None).ist_wochenmenu


def test_iso_ergaenzen():
    tage = [bm.Tag("Montag", "30. Nov"), bm.Tag("Dienstag", "1. Dez"), bm.Tag("Mittwoch", "")]
    bm.iso_ergaenzen(tage, dt.date(2026, 11, 30))
    assert [t.iso_datum for t in tage] == ["2026-11-30", "2026-12-01", "2026-12-02"]


def test_iso_ergaenzen_jahreswechsel():
    tage = [bm.Tag("Freitag", "1. Jan")]
    bm.iso_ergaenzen(tage, dt.date(2026, 12, 28))
    assert tage[0].iso_datum == "2027-01-01"


# --------------------------------------------------------------------------- #
# Spalte eines Tages auswerten
# --------------------------------------------------------------------------- #
def _zeile(top, text, fett=False, size=9):
    return {"top": top, "bottom": top + size, "text": text,
            "fonts": {"Arial-Bold" if fett else "Arial"}, "size": size}


def test_parse_spalte_rubriken_und_preise():
    zeilen = [
        _zeile(0, "Mittagsmenü", fett=True, size=10),
        _zeile(12, "Rindsgeschnetzeltes mit Rösti"),
        _zeile(22, "CHF 18.50"),
        _zeile(34, "Vegetarische Variante: Gemüsecurry 16.00"),
        _zeile(48, "Abendessen", fett=True, size=10),
        _zeile(60, "Suppe und Brot 9.–"),
    ]
    tag = bm._parse_spalte("Montag", "30. Nov", zeilen)
    assert (tag.wochentag, tag.datum) == ("Montag", "30. Nov")
    assert [r.name for r in tag.rubriken] == ["Mittagsmenü", "Abendessen"]
    mittag = tag.rubriken[0].gerichte
    assert mittag[0] == bm.Gericht("Rindsgeschnetzeltes mit Rösti", "CHF 18.50")
    assert mittag[1] == bm.Gericht("Vegetarische Variante: Gemüsecurry", "CHF 16.00")
    assert tag.rubriken[1].gerichte == [bm.Gericht("Suppe und Brot", "CHF 9.–")]


def test_parse_spalte_leer():
    tag = bm._parse_spalte("Montag", "30. Nov", [])
    assert tag.rubriken == []


# --------------------------------------------------------------------------- #
# Wochenhit-Band (Aufbau wie im Berit-PDF vom 7.12.2026)
# --------------------------------------------------------------------------- #
def _wort(text, x0, top, size=16, breite=None):
    x1 = x0 + (breite or len(text) * size * 0.5)
    return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + size, "size": size, "fontname": "Avenir"}


def _wochenhit_woerter(start_rechts):
    """Links gross "Wochenhit / vom … / bis …", rechts das Gericht ab start_rechts (y), darüber eine Tagesspalte."""
    spalte = [_wort("Biberlimousse", 733, 792, 15), _wort("CHF", 935, 792, 15), _wort("3.50", 975, 792, 15)]
    links = [_wort("Wochenhit", 62, 930, 24, 143), _wort("vom", 62, 968, 24), _wort("7.", 110, 968, 24),
             _wort("Dezember", 140, 968, 24), _wort("bis", 62, 1006, 24), _wort("13.", 100, 1006, 24),
             _wort("Dezember", 140, 1006, 24)]
    y = start_rechts
    rechts = [_wort("Linsenburger", 397, y), _wort("im", 495, y), _wort("Sesambun,", 515, y),
              _wort("Cocktailsauce,", 397, y + 24), _wort("Eisbergsalat,", 515, y + 24),
              _wort("Tomate", 397, y + 48), _wort("CHF", 733, y + 48), _wort("10.50", 770, y + 48),
              _wort("Als", 397, y + 98), _wort("Vorspeise", 425, y + 98), _wort("CHF", 733, y + 98), _wort("8.50", 770, y + 98)]
    return spalte + links + rechts


def test_wochenhit_beginnt_ueber_der_ueberschrift():
    # erste Gerichtzeile liegt höher als "Wochenhit" (Text rechts vertikal zentriert)
    gerichte, rest = bm._wochenhit_aus_woertern(_wochenhit_woerter(905))
    assert gerichte == [bm.Gericht("Linsenburger im Sesambun, Cocktailsauce, Eisbergsalat, Tomate",
                                   "CHF 10.50 · Als Vorspeise CHF 8.50")]
    # die Tagesspalte darüber gehört nicht zum Wochenhit
    assert [w["text"] for w in rest] == ["Biberlimousse", "CHF", "3.50"]


def test_wochenhit_beginnt_auf_hoehe_der_ueberschrift():
    gerichte, _ = bm._wochenhit_aus_woertern(_wochenhit_woerter(930))
    assert gerichte[0].beschreibung == "Linsenburger im Sesambun, Cocktailsauce, Eisbergsalat, Tomate"


def test_ohne_wochenhit_bleiben_woerter_unveraendert():
    woerter = [_wort("Montag,", 62, 80), _wort("7.", 130, 80)]
    assert bm._wochenhit_aus_woertern(woerter) == ([], woerter)


# --------------------------------------------------------------------------- #
# Menükarten auf der Website finden
# --------------------------------------------------------------------------- #
class _Antwort:
    def __init__(self, text):
        self.text = text


def test_finde_menukarten(monkeypatch):
    # So stehen die Daten (escaped) im Next.js-Payload der Seite
    html = (r'self.__next_f.push([1,"{\"title\":\"Wochenmenü 30.11.26\",'
            r'\"url\":\"https://example.org/files/woche.pdf?v=1\"},'
            r'{\"title\":\"Getränkekarte\",\"url\":\"https://example.org/files/getraenke.pdf\"},'
            r'{\"title\":\"Wochenmenü 30.11.26\",\"url\":\"https://example.org/files/woche.pdf?v=2\"}"])')
    monkeypatch.setattr(bm.netz.requests, "get", lambda *a, **k: _Antwort(html))
    karten = bm.finde_menukarten()
    assert karten == [
        bm.Menukarte("Wochenmenü 30.11.26", "https://example.org/files/woche.pdf?v=1", dt.date(2026, 11, 30)),
        bm.Menukarte("Getränkekarte", "https://example.org/files/getraenke.pdf", None),
    ]


def test_finde_menukarten_fallback(monkeypatch):
    html = '<a href="https://example.org/files/menu.pdf">Menü</a>'
    monkeypatch.setattr(bm.netz.requests, "get", lambda *a, **k: _Antwort(html))
    assert bm.finde_menukarten() == [bm.Menukarte("menu.pdf", "https://example.org/files/menu.pdf", None)]


# --------------------------------------------------------------------------- #
# lade_berit (quellen.py) – ohne Internet, PDF-Auswertung ersetzt
# --------------------------------------------------------------------------- #
def _berit_vorbereiten(monkeypatch):
    karte = bm.Menukarte("Wochenmenü 30.11.26", "https://example.org/woche.pdf", dt.date(2026, 11, 30))
    tage = [bm.Tag("Montag", "30. Nov", rubriken=[
        bm.Rubrik("Mittag", [bm.Gericht("Vegetarische Variante Risotto", "CHF 15.00")]),
        bm.Rubrik("Abendessen", [bm.Gericht("Suppe", "CHF 9.00")]),
    ])]
    wochenhit = [bm.Gericht("Wochenhit: Cordon bleu", "CHF 24.50")]
    monkeypatch.setattr(quellen, "_berit_karten", lambda: [karte])
    monkeypatch.setattr(quellen, "_download", lambda url: b"%PDF")
    monkeypatch.setattr(bm, "parse_pdf_mit_wochenhit", lambda daten: (tage, wochenhit))


def test_lade_berit(monkeypatch):
    _berit_vorbereiten(monkeypatch)
    r = quellen.lade_berit(dt.date(2026, 11, 30))
    assert r.fehler == ""
    assert r.dokument == "https://example.org/woche.pdf"
    assert r.info == "Wochenmenü 30.11.26"
    assert r.woche == [quellen.Eintrag("", "Cordon bleu", "CHF 24.50", "Wochenhit")]
    # nur Mittagessen, "Vegetarische Variante" wird zu "Vegi:"
    assert r.eintraege == [quellen.Eintrag("2026-11-30", "Vegi: Risotto", "CHF 15.00", "Mittag")]


def test_lade_berit_andere_woche(monkeypatch):
    _berit_vorbereiten(monkeypatch)
    r = quellen.lade_berit(dt.date(2026, 12, 7))
    assert r.eintraege == []
    assert "noch kein Wochenmenü" in r.fehler
    assert "Wochenmenü 30.11.26" in r.fehler


def test_hole_alle_kaputte_quelle_blockiert_nicht(monkeypatch):
    def lade_kaputt(montag):
        raise RuntimeError("Seite weg")

    def lade_gut(montag):
        return quellen.QuellenErgebnis("gut", "Gut", "#000", "")

    monkeypatch.setattr(quellen, "QUELLEN", [lade_kaputt, lade_gut])
    r = quellen.hole_alle(dt.date(2026, 11, 30))
    assert [x.id for x in r] == ["kaputt", "gut"]
    assert r[0].fehler == "Fehler beim Auslesen"          # kurz für die App
    assert r[0].details == "RuntimeError: Seite weg"     # ganze Meldung unter "Infos"
    assert r[1].fehler == ""


def test_iso_ergaenzen_jahreswechsel_rueckwaerts():
    # Woche ab Mo 1.1.2029: ein «29. Dez» in der Karte gehört ins Vorjahr (bisher 2029-12-29, Gericht verschwand)
    tage = [bm.Tag("Montag", "29. Dez")]
    bm.iso_ergaenzen(tage, dt.date(2029, 1, 1))
    assert tage[0].iso_datum == "2028-12-29"


def test_montag_von():
    assert bm.montag_von(dt.date(2026, 4, 7)) == dt.date(2026, 4, 6)    # Di nach Ostermontag
    assert bm.montag_von(dt.date(2026, 4, 6)) == dt.date(2026, 4, 6)
