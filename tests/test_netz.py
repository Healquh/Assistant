"""Tests für netz.py: Neuversuche bei Netzaussetzern und kurze Fehlermeldungen."""
import pytest
import requests

import netz


class _Antwort:
    def __init__(self, status=200, text="ok"):
        self.status_code, self.text = status, text


@pytest.fixture
def ohne_pausen(monkeypatch):
    pausen = []
    monkeypatch.setattr(netz.time, "sleep", pausen.append)
    return pausen


def _folge(monkeypatch, *ergebnisse):
    """requests.get liefert nacheinander die Ergebnisse (Exceptions werden geworfen)."""
    aufrufe = []

    def get(url, **kw):
        e = ergebnisse[len(aufrufe)]
        aufrufe.append(url)
        if isinstance(e, Exception):
            raise e
        return e

    monkeypatch.setattr(netz.requests, "get", get)
    return aufrufe


def test_erfolg_beim_ersten_versuch(monkeypatch, ohne_pausen):
    aufrufe = _folge(monkeypatch, _Antwort(text="hallo"))
    assert netz.hole("https://example.org").text == "hallo"
    assert len(aufrufe) == 1 and ohne_pausen == []


def test_dns_aussetzer_wird_wiederholt(monkeypatch, ohne_pausen):
    aufrufe = _folge(monkeypatch, requests.ConnectionError("Failed to resolve"), _Antwort(text="da"))
    assert netz.hole("https://example.org").text == "da"
    assert len(aufrufe) == 2 and ohne_pausen == [netz.PAUSEN[0]]


def test_serverfehler_wird_wiederholt(monkeypatch, ohne_pausen):
    _folge(monkeypatch, _Antwort(503), requests.Timeout(), _Antwort(text="da"))
    assert netz.hole("https://example.org").text == "da"
    assert ohne_pausen == list(netz.PAUSEN[:2])


def test_nach_allen_versuchen_kommt_der_fehler(monkeypatch, ohne_pausen):
    n = len(netz.PAUSEN) + 1
    aufrufe = _folge(monkeypatch, *[requests.ConnectionError("weg")] * n)
    with pytest.raises(requests.ConnectionError):
        netz.hole("https://example.org")
    assert len(aufrufe) == n and ohne_pausen == list(netz.PAUSEN)


def test_letzte_5xx_antwort_wird_zurueckgegeben(monkeypatch, ohne_pausen):
    _folge(monkeypatch, *[_Antwort(500)] * len(netz.PAUSEN), _Antwort(502))
    assert netz.hole("https://example.org").status_code == 502


def test_404_wird_nicht_wiederholt(monkeypatch, ohne_pausen):
    aufrufe = _folge(monkeypatch, _Antwort(404))
    assert netz.hole("https://example.org").status_code == 404
    assert len(aufrufe) == 1


def test_kurzer_fehler():
    assert netz.kurzer_fehler(requests.ConnectionError("x")) == "Website nicht erreichbar"
    assert netz.kurzer_fehler(requests.ReadTimeout("x")) == "Website antwortet nicht"
    assert netz.kurzer_fehler(ValueError("x")) == "Fehler beim Auslesen"
