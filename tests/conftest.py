"""Gemeinsame Hilfen: Attrappen laden, erfundene Bestellungen, Kassenzettel und Dokumente aus Paperless.

Alle Namen, Beträge und Nummern sind frei erfunden (Musterhandel, Musterstadt) – das Repo ist öffentlich.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ha_attrappe  # noqa: E402

ha_attrappe.installieren()

PAKET = Path(__file__).resolve().parents[1] / "custom_components" / "pebs_garantieablaufliste"
HEUTE = date(2026, 12, 17)
ZEIT = "2026-12-17T10:00:00+01:00"


def bestellung(i: int, artikel: str, preis: float, datum: str, *, gruppe: str = "Elektronik & Computer",
               shop: str = "Musterhandel", menge: int = 1, nummer: str = "", **mehr: Any) -> dict[str, Any]:
    """Zeile der peBs Bestellliste, wie der Dienst bestellliste.bestellungen sie liefert."""
    return {"i": i, "s": shop, "o": nummer or f"MH-{i:06d}", "d": datum, "a": artikel, "q": menge, "p": preis,
            "g": gruppe, "w": "Familie", **mehr}


def kassenzettel(pid: int, datum: str, positionen: list[dict[str, Any]], *, haendler: str = "Musterbaumarkt",
                 person: str = "") -> dict[str, Any]:
    """Kassenzettel, wie pebs_assistent.einkauf_belege ihn liefert."""
    return {"id": f"d{pid}", "paperless_id": pid, "titel": f"Kassenbon {haendler}", "datum": datum, "person": person,
            "stand": "ausgewertet", "abgeschlossen": True,
            "einkauf": {"haendler": haendler, "filiale": "Musterstadt", "datum": datum, "summe": 0.0,
                        "positionen": positionen}}


def position(name: str, preis: float, kategorie: str = "elektro", **mehr: Any) -> dict[str, Any]:
    return {"text": name.upper(), "name": name, "menge": 1, "einheit": "stk", "preis": preis, "typ": "ware",
            "kategorie": kategorie, **mehr}


def dokument(pid: int, titel: str, datum: str, *, korrespondent: str = "", typ: str = "Rechnung",
             hinzugefuegt: str = "", gefunden: list[str] | None = None) -> dict[str, Any]:
    """Dokument aus Paperless, wie quellen.Paperless.suchen es liefert."""
    return {"paperless_id": pid, "titel": titel, "datum": datum, "korrespondent": korrespondent, "typ": typ,
            "hinzugefuegt": hinzugefuegt or f"{datum}T09:00:00+01:00", "gefunden": list(gefunden or [])}


@pytest.fixture
def hass() -> ha_attrappe.FakeHass:
    ha_attrappe._SIGNALE.clear()
    ha_attrappe.UHR.stellen(ha_attrappe.datetime(2026, 12, 17, 10, 0, tzinfo=ha_attrappe.ZEITZONE))
    return ha_attrappe.FakeHass()
