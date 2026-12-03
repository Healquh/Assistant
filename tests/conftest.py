"""Gemeinsame Einstellungen für die Tests: die Skripte im Ordner scraper/ importierbar machen."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
