"""Ablauf mit Attrappen von Home Assistant: Dienste, Rechte, Quellen, Belege, Beleg-Ansicht, Sensor."""

from __future__ import annotations

import asyncio
import functools
import types
from typing import Any

import ha_attrappe
import pytest
from conftest import bestellung, dokument, kassenzettel, position

import custom_components.pebs_garantieablaufliste as paket
from custom_components.pebs_garantieablaufliste import sensor
from custom_components.pebs_garantieablaufliste.const import DOMAIN


def laufen(test: Any) -> Any:
    """Asynchroner Test ohne pytest-asyncio (in der Action ist nur pytest installiert)."""

    @functools.wraps(test)
    def synchron(*args: Any, **kwargs: Any) -> Any:
        return asyncio.run(test(*args, **kwargs))

    return synchron


async def _einrichten(hass: ha_attrappe.FakeHass, zeilen: list[dict[str, Any]] | None = None,
                      zettel: list[dict[str, Any]] | None = None) -> Any:
    if zeilen is not None:
        hass.services.async_register("bestellliste", "bestellungen", lambda call: {
            "ok": True, "anzahl": len(zeilen), "bestellungen": zeilen, "stand": "2026-12-17"})
    if zettel is not None:
        hass.services.async_register("pebs_assistent", "einkauf_belege", lambda call: {
            "ok": True, "anzahl": len(zettel), "dokumente": zettel})
        hass.services.async_register("pebs_assistent", "offene_dokumente", lambda call: {"ok": True})
    await paket.async_setup(hass, {})
    entry = ha_attrappe.ConfigEntry(hass)
    hass.config_entries.eintraege[DOMAIN] = [entry]
    assert await paket.async_setup_entry(hass, entry)
    return entry.runtime_data


async def _dienst(hass: ha_attrappe.FakeHass, name: str, daten: dict[str, Any] | None = None,
                  benutzer: str | None = None) -> Any:
    return await hass.services.async_call(DOMAIN, name, daten or {}, blocking=True, return_response=True,
                                          benutzer=benutzer)


class FalschesPaperless:
    """Paperless mit erfundenen Dokumenten: Suche nach Inhalt (Bestellnummer, Betrag), Absender, Titel, Neueste."""

    def __init__(self, docs: list[dict[str, Any]], inhalte: dict[int, str] | None = None) -> None:
        self.docs = docs
        self.inhalte = inhalte or {}
        self.suchen_aufrufe: list[dict[str, Any]] = []

    def zugang(self) -> dict[str, Any]:
        return {"url": "http://paperless.invalid", "token": "x", "ssl": True}

    async def suchen(self, params: dict[str, Any], weg: str = "", anzahl: int = 25) -> list[dict[str, Any]]:
        self.suchen_aufrufe.append(dict(params))
        aus = []
        for d in self.docs:
            ok = True
            if "content__icontains" in params:
                ok = params["content__icontains"].lower() in self.inhalte.get(d["paperless_id"], "").lower()
            elif "correspondent__name__icontains" in params:
                ok = params["correspondent__name__icontains"].lower() in d["korrespondent"].lower()
            elif "title__icontains" in params:
                ok = params["title__icontains"].lower() in d["titel"].lower()
            elif "title_content" in params:
                t = params["title_content"].lower()
                ok = t in d["titel"].lower() or t in self.inhalte.get(d["paperless_id"], "").lower()
            if ok:
                aus.append({**d, "gefunden": [weg] if weg else []})
        if params.get("ordering") == "-added":
            aus.sort(key=lambda d: d["hinzugefuegt"], reverse=True)
        return aus[:anzahl]

    async def neueste(self, anzahl: int = 25) -> list[dict[str, Any]]:
        return await self.suchen({"ordering": "-added"}, "neu", anzahl)

    async def angaben(self, pid: int) -> dict[str, Any]:
        return next({**d, "gefunden": []} for d in self.docs if d["paperless_id"] == pid)

    async def laden(self, pid: int, art: str = "") -> tuple[bytes, str, str]:
        return b"%PDF-1.4 erfunden", "application/pdf", f"beleg-{pid}.pdf"


@laufen
async def test_vorschlaege_im_assistenten_eintragen(hass):
    zeilen = [bestellung(1, "Monitor Muster 27", 199.0, "2026-11-01"),
              bestellung(2, "Kabel", 5.0, "2026-11-01")]
    zettel = [kassenzettel(301, "2026-12-11", [position("Akku-Rasenmäher Muster R3", 249.0, "haus_garten")])]
    kern = await _einrichten(hass, zeilen, zettel)
    r = await _dienst(hass, "aktualisieren")
    assert r["ok"] and r["vorschlaege"] == 2
    offen = await _dienst(hass, "assistent_offen")
    assert offen["ok"] and offen["name"] == "peBs Garantieablaufliste"
    g = next(x for x in offen["gruppen"] if x["key"] == "vorschlaege")
    assert {e["id"] for e in g["eintraege"]} == {"b1", "k301:0:24900"}
    k = next(e for e in g["eintraege"] if e["id"] == "k301:0:24900")
    assert k["paperless_id"] == 301  # der Assistent zeigt den Kassenzettel im Eintrag
    r = await _dienst(hass, "assistent_entscheiden", {"gruppe": "vorschlaege", "id": "b1", "aktion": "eintragen"})
    assert r["ok"] and "Monitor" in r["text"]
    r = await _dienst(hass, "assistent_entscheiden", {"gruppe": "vorschlaege", "id": "k301:0:24900",
                                                      "aktion": "keine"})
    assert r["ok"]
    d = await _dienst(hass, "daten")
    assert [e["artikel"] for e in d["eintraege"]] == ["Monitor Muster 27"]
    assert d["zaehler"]["vorschlaege"] == 0 and d["verworfen"] == 1 and d["assistent"] is True
    assert hass.speicher[DOMAIN]["eintraege"]  # gespeichert
    kern.async_stop()


@laufen
async def test_rechte_nur_admins_und_belege(hass):
    kern = await _einrichten(hass)
    hass.auth.benutzer["kind"] = types.SimpleNamespace(is_admin=False)
    hass.auth.benutzer["papa"] = types.SimpleNamespace(is_admin=True)
    r = await _dienst(hass, "eintrag", {"artikel": "Tablet Muster T10", "kaufdatum": "2026-10-01",
                                        "dauer_monate": 24}, benutzer="kind")
    assert r["ok"]
    eid = r["id"]
    # Belege aus Paperless zuordnen und suchen: nur Administratoren
    r = await _dienst(hass, "beleg", {"id": eid, "paperless_id": 5, "titel": "Rechnung"}, benutzer="kind")
    assert not r["ok"] and "Administratoren" in r["fehler"]
    r = await _dienst(hass, "belege_suchen", {"id": eid}, benutzer="kind")
    assert not r["ok"]
    assert not (await _dienst(hass, "einstellungen", {"bald_tage": 10}, benutzer="kind"))["ok"]
    assert (await _dienst(hass, "beleg", {"id": eid, "paperless_id": 5, "titel": "Rechnung"}, benutzer="papa"))["ok"]
    assert kern.beleg_erlaubt(5, False) and not kern.beleg_erlaubt(6, False) and kern.beleg_erlaubt(6, True)
    assert (await _dienst(hass, "daten", benutzer="kind"))["admin"] is False
    # nur Administratoren: andere dürfen gar nichts mehr
    assert (await _dienst(hass, "einstellungen", {"nur_admins": True}, benutzer="papa"))["ok"]
    with pytest.raises(ha_attrappe.Unauthorized):
        await _dienst(hass, "daten", benutzer="kind")
    assert not kern.beleg_erlaubt(5, False)
    kern.async_stop()


@laufen
async def test_beleg_ansicht(hass):
    kern = await _einrichten(hass)
    kern.paperless = FalschesPaperless([dokument(5, "Rechnung", "2026-10-01")])
    r = await _dienst(hass, "eintrag", {"artikel": "Tablet", "kaufdatum": "2026-10-01", "dauer_monate": 24})
    await _dienst(hass, "beleg", {"id": r["id"], "paperless_id": 5})
    assert kern.sp["eintraege"][r["id"]]["belege"][0]["titel"] == "Rechnung"  # Titel aus Paperless
    ansicht = hass.http.ansichten[0]
    assert ansicht.url == "/api/pebs_garantieablaufliste/beleg/{pid}"

    def anfrage(admin: bool, art: str = "") -> Any:
        return {"hass_user": types.SimpleNamespace(is_admin=admin)} | {"_q": {"art": art}}

    class Anfrage(dict):
        @property
        def query(self) -> dict[str, str]:
            return self["_q"]

    antwort = await ansicht.get(Anfrage(anfrage(False)), "5")
    assert antwort.status == 200 and antwort.body.startswith(b"%PDF") and antwort.content_type == "application/pdf"
    assert "beleg-5.pdf" in antwort.headers["Content-Disposition"]
    assert (await ansicht.get(Anfrage(anfrage(False)), "6")).status == 403
    assert (await ansicht.get(Anfrage(anfrage(True)), "6")).status == 200
    assert (await ansicht.get(Anfrage(anfrage(True)), "6x")).status == 404
    kern.async_stop()


@laufen
async def test_beleg_ueber_bestellnummer_und_nach_dem_hochladen(hass):
    kern = await _einrichten(hass)
    docs = [dokument(10, "Rechnung Musterhandel", "2026-11-03", korrespondent="Musterhandel"),
            dokument(11, "Lieferschein", "2026-11-04", typ="Lieferschein")]
    kern.paperless = FalschesPaperless(docs, {10: "Bestellnummer MH-4711 Summe 199,00", 11: "MH-4711"})
    a = await _dienst(hass, "eintrag", {"artikel": "Monitor", "kaufdatum": "2026-11-01", "dauer_monate": 24,
                                        "bestellnummer": "MH-4711", "haendler": "Musterhandel", "kaufpreis": 199})
    await kern.aktualisieren("test", {"belege"})
    e = kern.sp["eintraege"][a["id"]]
    assert [b["paperless_id"] for b in e["belege"]] == [10] and e["belege"][0]["von"] == "auto"
    # Beleg entfernt → wird nicht wieder von selbst zugeordnet
    await _dienst(hass, "beleg", {"id": a["id"], "aktion": "weg", "paperless_id": 10})
    kern.sp["eintraege"][a["id"]]["beleg_gesucht"] = None
    await kern.aktualisieren("test", {"belege"})
    assert [b["paperless_id"] for b in kern.sp["eintraege"][a["id"]]["belege"]] == [11]  # dann eindeutig: Nr. 11

    # Hochladen im Assistenten: das neue Dokument kommt zum wartenden Eintrag
    b = await _dienst(hass, "eintrag", {"artikel": "Staubsauger", "kaufdatum": "2026-12-10", "dauer_monate": 24})
    assert (await _dienst(hass, "beleg", {"id": b["id"], "aktion": "erwarten"}))["ok"]
    kern.paperless.docs.append(dokument(12, "scan.pdf", "2026-12-17", hinzugefuegt="2026-12-17T10:03:00+01:00",
                                        typ=""))
    ha_attrappe.UHR.stellen(ha_attrappe.datetime(2026, 12, 17, 10, 5, tzinfo=ha_attrappe.ZEITZONE))
    r = await kern.aktualisieren("test", {"erwartet"})
    assert "Staubsauger" in r["text"]
    assert [x["paperless_id"] for x in kern.sp["eintraege"][b["id"]]["belege"]] == [12]
    kern.async_stop()


@laufen
async def test_eine_rechnung_fuer_alle_artikel_derselben_bestellung(hass):
    kern = await _einrichten(hass)
    docs = [dokument(30, "Rechnung Musterhandel", "2026-11-03", korrespondent="Musterhandel"),
            dokument(31, "Rechnung Musterladen", "2026-11-03", korrespondent="Musterladen")]
    kern.paperless = FalschesPaperless(docs, {30: "Bestellnummer MH-5150 Schrank Paneele",
                                              31: "Auftrag ML-0815, Rückfrage zu MH-9999"})
    angaben = {"kaufdatum": "2026-11-01", "dauer_monate": 24, "haendler": "Musterhandel"}
    a = await _dienst(hass, "eintrag", {"artikel": "Schrank", "bestellnummer": "MH-5150", **angaben})
    b = await _dienst(hass, "eintrag", {"artikel": "Paneele", "bestellnummer": "MH-5150", **angaben})
    c = await _dienst(hass, "eintrag", {"artikel": "Lampe", "bestellnummer": "ML-0815", **angaben})
    d = await _dienst(hass, "eintrag", {"artikel": "Kabel", "bestellnummer": "MH-9999", **angaben})
    await kern.aktualisieren("test", {"belege"})
    belege = {k: [x["paperless_id"] for x in kern.sp["eintraege"][v["id"]]["belege"]]
              for k, v in {"a": a, "b": b, "c": c, "d": d}.items()}
    assert belege == {"a": [30], "b": [30], "c": [31], "d": []}  # d: Nr. 31 gehört schon zu einer anderen Bestellung
    r = await _dienst(hass, "belege_suchen", {"id": b["id"], "text": "Rechnung"})
    treffer = {t["paperless_id"]: t for t in r["treffer"]}
    assert "gehoert_zu" not in treffer[30] and treffer[31]["gehoert_zu"] == "Lampe"
    kern.async_stop()


@laufen
async def test_belege_suchen_geordnet(hass):
    kern = await _einrichten(hass)
    docs = [dokument(20, "Kontoauszug November", "2026-11-30", typ="Kontoauszug"),
            dokument(21, "Rechnung 99812", "2026-11-02", korrespondent="Musterhandel GmbH"),
            dokument(22, "Kassenbon Musterhandel", "2026-11-01", korrespondent="Musterhandel GmbH", typ="Kassenzettel")]
    kern.paperless = FalschesPaperless(docs, {20: "Musterhandel 199,00", 21: "Monitor 199,00", 22: "Bon 4,99"})
    a = await _dienst(hass, "eintrag", {"artikel": "Monitor Muster 27", "kaufdatum": "2026-11-01", "kaufpreis": 199,
                                        "haendler": "Musterhandel", "dauer_monate": 24})
    await _dienst(hass, "beleg", {"id": (await _dienst(hass, "eintrag", {"artikel": "Anderes"}))["id"],
                                  "paperless_id": 22})
    r = await _dienst(hass, "belege_suchen", {"id": a["id"]})
    assert r["ok"] and [t["paperless_id"] for t in r["treffer"]][:2] == [21, 20]
    assert "Betrag steht drin" in r["treffer"][0]["warum"]
    assert next(t for t in r["treffer"] if t["paperless_id"] == 22)["gehoert_zu"] == "Anderes"
    assert any("Betrag" in g for g in r["gesucht"])
    r = await _dienst(hass, "belege_suchen", {"text": "Kassenbon"})
    assert [t["paperless_id"] for t in r["treffer"]] == [22]
    kern.async_stop()


@laufen
async def test_sensor_und_ort(hass):
    kern = await _einrichten(hass)
    await _dienst(hass, "eintrag", {"artikel": "Kühlschrank", "kaufdatum": "2025-01-20", "dauer_monate": 24})
    s = sensor.BaldSensor(kern.entry)
    assert s.native_value == 1 and s.entity_id == "sensor.pebs_garantieablaufliste"
    attr = s.extra_state_attributes
    assert attr["aktiv"] == 1 and attr["naechstes_ende"] == "2027-01-20"
    assert attr["naechste"][0]["artikel"] == "Kühlschrank"
    assert await kern.ort() == {}
    kern.async_stop()


@laufen
async def test_ohne_quellen_kein_fehler(hass):
    kern = await _einrichten(hass)
    r = await _dienst(hass, "aktualisieren")
    assert r["ok"] and r["vorschlaege"] == 0
    d = await _dienst(hass, "daten")
    assert d["quellen"]["bestellliste"]["da"] is False and d["paperless"]["da"] is False
    r = await _dienst(hass, "belege_suchen", {"text": "x"})
    assert not r["ok"] and "Paperless" in r["fehler"]
    dg = await _dienst(hass, "diagnose")
    assert dg["eintraege"] == 0 and dg["version"]
    kern.async_stop()
