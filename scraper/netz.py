"""
Webseiten laden mit automatischen Neuversuchen.

Kurze Netzaussetzer (z. B. Namensauflösung/DNS im GitHub-Runner, Zeitüberschreitung, Serverfehler 5xx)
sollen nicht gleich zu einer Fehlermeldung in der App führen: bis zu 4 Versuche mit wachsenden Pausen (gut 1½ Minuten insgesamt).
"""
from __future__ import annotations

import time

import requests

PAUSEN = (5, 20, 60)      # Sekunden vor dem 2., 3. und 4. Versuch (Webserver wie Gemsli sind für GitHub zeitweise kurz weg)
_WIEDERHOLBAR = (requests.ConnectionError, requests.Timeout)


def hole(url: str, headers: dict | None = None, timeout: float = 30) -> requests.Response:
    """GET mit Neuversuchen bei Verbindungsfehlern und 5xx; der letzte Fehler wird weitergereicht."""
    for versuch in range(len(PAUSEN) + 1):
        letzter = versuch == len(PAUSEN)
        try:
            antwort = requests.get(url, headers=headers, timeout=timeout)
        except _WIEDERHOLBAR as e:
            if letzter:
                raise
            print(f"  {url}: {type(e).__name__} – neuer Versuch in {PAUSEN[versuch]} s")
        else:
            if getattr(antwort, "status_code", 200) < 500 or letzter:
                return antwort
            print(f"  {url}: HTTP {antwort.status_code} – neuer Versuch in {PAUSEN[versuch]} s")
        time.sleep(PAUSEN[versuch])


def hole_mit_umweg(url: str, umweg: str, headers: dict | None = None, timeout: float = 30) -> requests.Response:
    """Erst direkt (ein Versuch); ist die Seite nicht erreichbar, über einen öffentlichen Zwischendienst (umweg).
    Manche Webserver (z. B. Gemsli) lassen die GitHub-Server seit Dezember 2026 nicht mehr durch – von anderswo schon."""
    try:
        antwort = requests.get(url, headers=headers, timeout=min(timeout, 20))
        if getattr(antwort, "status_code", 200) < 500:
            return antwort
        print(f"  {url}: HTTP {antwort.status_code} – versuche Umweg")
    except _WIEDERHOLBAR as e:
        print(f"  {url}: {type(e).__name__} – versuche Umweg")
    return hole(umweg, headers, timeout)


def kurzer_fehler(e: Exception) -> str:
    """Verständliche Kurzmeldung für die App (Details separat)."""
    if isinstance(e, requests.ConnectionError):
        return "Website nicht erreichbar"
    if isinstance(e, requests.Timeout):
        return "Website antwortet nicht"
    if isinstance(e, requests.HTTPError):
        return "Website meldet einen Fehler"
    return "Fehler beim Auslesen"
