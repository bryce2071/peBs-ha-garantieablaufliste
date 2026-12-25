"""Zusammenspiel mit der echten Logik von peBs Geräteverwaltung in Kurzform: Übernahme, Abbild, Zurückschreiben."""

import copy

import pytest
from conftest import bestellung
from test_kern import FalschesPaperless, _dienst, _einrichten, laufen

from custom_components.pebs_garantieablaufliste.const import DOMAIN


class Geraete:
    def __init__(self, hass):
        self.liste, self.uebernommen, self.kaputt = {}, "", False
        hass.services.async_register("pebs_geraeteverwaltung", "garantie_daten", lambda call: {
            "ok": True, "uebernommen": self.uebernommen, "eintraege": list(self.liste.values())})
        hass.services.async_register("pebs_geraeteverwaltung", "garantie_speichern", self.speichern)

    def speichern(self, call):
        if self.kaputt:
            return {"ok": False, "fehler": "kaputt"}
        assert bool(call.data.get("erstmals")) != bool(self.uebernommen)
        self.uebernommen = "ja"
        self.liste.update({e["id"]: copy.deepcopy(e) for e in call.data["eintraege"]})
        return {"ok": True}


@pytest.fixture
def zeilen():
    return [bestellung(1, "Muster Bohrer", 99.0, "2026-11-01")]


@laufen
async def test_uebernahme_abbild_und_zurueckschreiben(hass, zeilen):
    kern = await _einrichten(hass, zeilen, [])
    kern.paperless = FalschesPaperless([])
    alt = (await _dienst(hass, "eintrag", {"artikel": "Altes Gerät", "kaufdatum": "2026-01-01", "dauer": 24}))["id"]
    g = Geraete(hass)
    await kern.aktualisieren("hand")
    assert set(g.liste) == {alt} and (await _dienst(hass, "daten"))["aus_geraeten"]
    # Änderung am Gerät → Liste folgt; verschwundene Geräte fallen heraus
    g.liste[alt]["dauer_monate"] = 36
    await kern.aktualisieren("neu:geraete", {"geraete"})
    assert (await _dienst(hass, "daten"))["eintraege"][0]["ende"] == "2029-01-01"
    # Vorschlag übernehmen → neues Gerät
    v = (await _dienst(hass, "daten"))["vorschlaege"][0]
    assert (await _dienst(hass, "vorschlag", {"key": v["key"], "aktion": "eintragen"}))["ok"]
    neu = next(e for e in g.liste.values() if e["artikel"] == "Muster Bohrer")
    assert neu["quelle"]["key"] == v["key"]
    assert not (await _dienst(hass, "eintrag", {"id": alt, "aktion": "loeschen"}))["ok"] and alt in g.liste
    del g.liste[alt]
    await kern.aktualisieren("neu:geraete", {"geraete"})
    assert [e["id"] for e in (await _dienst(hass, "daten"))["eintraege"]] == [neu["id"]]
    merk = g.liste.pop(neu["id"])  # Gerät gelöscht: der Kauf kommt nicht wieder als Vorschlag
    await kern.aktualisieren("neu:geraete", {"geraete"})
    assert (await _dienst(hass, "daten"))["vorschlaege"] == []
    g.liste[neu["id"]] = merk
    await kern.aktualisieren("neu:geraete", {"geraete"})
    # Speichern scheitert → gemeldet, Liste bleibt beim Stand der Geräte
    g.kaputt = True
    r = await _dienst(hass, "eintrag", {"id": neu["id"], "notiz": "x"})
    assert not r["ok"] and "kaputt" in r["fehler"]
    assert (await _dienst(hass, "daten"))["eintraege"][0]["notiz"] == ""


@laufen
async def test_ohne_geraeteverwaltung_nach_der_uebernahme_bleibt_der_stand(hass, zeilen):
    kern = await _einrichten(hass, zeilen, [])
    kern.paperless = FalschesPaperless([])
    alt = (await _dienst(hass, "eintrag", {"artikel": "Altes Gerät", "kaufdatum": "2026-01-01"}))["id"]
    g = Geraete(hass)
    await kern.aktualisieren("hand")
    g.uebernommen = ""  # Speicher der Geräteverwaltung verloren: nichts überschreiben
    assert not (await kern.aktualisieren("hand"))["ok"]
    for d in ("garantie_daten", "garantie_speichern"):
        del hass.services.liste[("pebs_geraeteverwaltung", d)]
    assert not (await kern.aktualisieren("hand"))["ok"]
    assert not (await _dienst(hass, "eintrag", {"id": alt, "notiz": "x"}))["ok"]
    assert len((await _dienst(hass, "daten"))["eintraege"]) == 1 and hass.speicher[DOMAIN]["eintraege"]
