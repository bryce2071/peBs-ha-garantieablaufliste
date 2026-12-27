"""Ablauf in Home Assistant: Speicher, Quellen lesen (Bestellungen, Kassenzettel), auswerten, Belege in Paperless
suchen und zuordnen, Dienste und Entscheidungen im peBs Assistenten."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import logik, quellen
from .const import (
    ARTEN,
    ASSISTENT_DOMAIN,
    ASSISTENT_SIGNAL,
    AUTO_SUCHE_JE_LAUF,
    AUTO_SUCHE_TAGE,
    BELEG_URL,
    BELEG_VON,
    ERWARTET_TAKT_MIN,
    GERAETE_NACHLAUF_S,
    GERAETE_SIGNAL,
    INTERVALL_MIN,
    KARTE_TYP,
    NACHLAUF_S,
    NAME,
    QUELLEN,
    SIGNAL_NEU,
    SPEICHER_SCHLUESSEL,
    SPEICHER_VERSION,
    START_VERZOEGERUNG_S,
    VERBUND_KARTE,
    VERBUND_NAME,
    VERSION,
)

_LOGGER = logging.getLogger(__name__)
ORTE_S = 10 * 60


def _abdruck(daten: Any) -> str:
    """Prüfsumme eines Stands – um festzustellen, ob sich etwas geändert hat."""
    return hashlib.sha1(json.dumps(daten, sort_keys=True, default=str).encode()).hexdigest()


def _karten(knoten: Any, tiefe: int = 0) -> Any:
    """Alle Karten unter einer Ansicht (auch in Abschnitten, Stapeln und bedingten Karten)."""
    if tiefe > 10:
        return
    if isinstance(knoten, list):
        for x in knoten:
            yield from _karten(x, tiefe + 1)
    elif isinstance(knoten, dict):
        if tiefe and isinstance(knoten.get("type"), str):
            yield knoten
        for wert in knoten.values():
            if isinstance(wert, (dict, list)):
                yield from _karten(wert, tiefe + 1)


class Kern:
    """Hält Speicher, gelesene Quellen und das Ergebnis."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store = Store(hass, SPEICHER_VERSION, SPEICHER_SCHLUESSEL)
        self.sp: dict[str, Any] = logik.speicher_sauber({})
        self.erg: dict[str, Any] = {}
        self.paperless = quellen.Paperless(hass)
        self.bestellungen: list[dict[str, Any]] = []
        self.kassenzettel: list[dict[str, Any]] = []
        self.kategorien: dict[str, str] = {}
        self.quellen: dict[str, dict[str, Any]] = {
            "bestellliste": {"da": None, "anzahl": 0, "stand": "", "fehler": ""},
            "kassenzettel": {"da": None, "anzahl": 0, "fehler": ""},
        }
        self.stand: dict[str, Any] = {"zeit": None, "laeuft": False, "fehler": [], "grund": "", "meldungen": []}
        self._abmelden: list[Callable[[], None]] = []
        self._nachlauf: dict[str, Callable[[], None]] = {}
        self._sperre = asyncio.Lock()
        self._rechnung = 0
        self._abbild: dict[str, Any] = {}  # Einträge, wie sie zuletzt aus der Geräteverwaltung kamen
        self._orte: dict[str, Any] = {}
        self._orte_zeit = 0.0

    # ------------------------------------------------------------ Start und Speicher

    async def async_laden(self) -> None:
        self.sp = logik.speicher_sauber(await self.store.async_load())
        await self._rechnen()

    async def async_start(self) -> None:
        self._abmelden.append(async_call_later(self.hass, START_VERZOEGERUNG_S, self._zeitplan))
        self._abmelden.append(async_track_time_interval(self.hass, self._zeitplan, timedelta(minutes=INTERVALL_MIN)))
        # Solange nach „Beleg hochladen“ ein Beleg erwartet wird: regelmäßig in Paperless nachsehen
        self._abmelden.append(async_track_time_interval(self.hass, self._erwartet_takt,
                                                        timedelta(minutes=ERWARTET_TAKT_MIN)))
        # Der Assistent hat gespeichert (neuer Kassenzettel, neues Dokument): bald nachsehen
        self._abmelden.append(async_dispatcher_connect(
            self.hass, ASSISTENT_SIGNAL, callback(lambda *_a: self._anstossen("assistent"))))
        # In der Geräteverwaltung hat sich etwas geändert: gleich nachziehen
        self._abmelden.append(async_dispatcher_connect(
            self.hass, GERAETE_SIGNAL, callback(lambda *_a: self._anstossen("geraete", GERAETE_NACHLAUF_S))))
        self._anstossen("geraete", GERAETE_NACHLAUF_S)

    @callback
    def async_stop(self) -> None:
        for weg in self._abmelden:
            weg()
        self._abmelden.clear()
        for weg in self._nachlauf.values():
            weg()
        self._nachlauf.clear()

    def _speichern(self) -> None:
        self.store.async_delay_save(lambda: self.sp, 2)

    @callback
    def _anstossen(self, teil: str, warten: float = NACHLAUF_S) -> None:
        """Nach einem Signal sammeln, dann einmal neu lesen (assistent: Kassenzettel und erwartete Belege; alles:
        alle Quellen; belege: Belege über die Bestellnummer suchen)."""
        if teil in self._nachlauf:
            return

        async def los(_jetzt: Any = None) -> None:
            self._nachlauf.pop(teil, None)
            teile = {"assistent": {"kassenzettel", "erwartet"}, "belege": {"belege"},
                     "geraete": {"geraete"}}.get(
                teil, {"bestellliste", "kassenzettel", "erwartet", "belege"})
            await self.aktualisieren(f"neu:{teil}", teile)

        self._nachlauf[teil] = async_call_later(self.hass, warten, los)

    async def _zeitplan(self, *_: Any) -> None:
        await self.aktualisieren("zeitplan")

    async def _erwartet_takt(self, *_: Any) -> None:
        if self.sp["erwartet"]:
            await self.aktualisieren("erwartet", {"erwartet"})

    # ------------------------------------------------------------ Geräteverwaltung (führend, ab 2.0.0)

    async def _geraete_holen(self) -> None:
        """Einträge aus der Geräteverwaltung. Beim ersten Mal bekommt sie einmalig alle bisherigen Einträge."""
        r = await quellen.geraete(self.hass)
        if r is None:
            if self.sp["aus_geraeten"]:
                raise quellen.QuellenFehler("peBs Geräteverwaltung läuft nicht – die Liste zeigt den letzten Stand.")
            return  # ohne Geräteverwaltung wie früher
        if not r.get("uebernommen"):
            if self.sp["aus_geraeten"]:
                raise quellen.QuellenFehler("peBs Geräteverwaltung ist leer – die Liste zeigt den letzten Stand.")
            await quellen.geraete_speichern(self.hass, {
                "erstmals": True, "eintraege": list(copy.deepcopy(self.sp["eintraege"]).values()),
                "nur_admins": self.sp["einstellungen"]["nur_admins"]})
            r = await quellen.geraete(self.hass) or {}
            if len(r.get("eintraege") or []) < len(self.sp["eintraege"]):
                raise quellen.QuellenFehler("Übernahme in die Geräteverwaltung unvollständig – Liste unverändert.")
        self.sp["aus_geraeten"] = self.sp["aus_geraeten"] or dt_util.now().isoformat(timespec="seconds")
        logik.eintraege_uebernehmen(self.sp, r.get("eintraege"), dt_util.now().isoformat(timespec="seconds"))
        self._abbild = copy.deepcopy(self.sp["eintraege"])

    async def _geraete_melden(self) -> None:
        """Was hier geändert wurde, ans Gerät schreiben. Klappt das nicht, gilt wieder der Stand der Geräte."""
        if not self.sp["aus_geraeten"]:
            return
        neu = logik.geaenderte(self._abbild, self.sp["eintraege"])
        if not neu:
            return
        try:
            await quellen.geraete_speichern(self.hass, {"eintraege": neu})
        except quellen.QuellenFehler:
            self.sp["eintraege"] = copy.deepcopy(self._abbild)
            raise
        self._abbild = copy.deepcopy(self.sp["eintraege"])

    # ------------------------------------------------------------ Lesen und Rechnen

    async def aktualisieren(self, grund: str = "hand", teile: set[str] | None = None) -> dict[str, Any]:
        """Quellen neu lesen und neu auswerten. Läuft schon eine, wird gewartet."""
        teile = teile or {"bestellliste", "kassenzettel", "erwartet", "belege"}
        hand = grund == "hand"
        async with self._sperre:
            sp_vorher, erg_vorher, fehler_vorher = _abdruck(self.sp), _abdruck(self.erg), list(self.stand["fehler"])
            if hand:
                self.stand["laeuft"] = True
                async_dispatcher_send(self.hass, SIGNAL_NEU)
            fehler: list[str] = []
            meldungen: list[str] = []
            bereit = True
            try:
                await self._geraete_holen()
            except quellen.QuellenFehler as err:
                fehler.append(str(err))
                bereit = False
            if "bestellliste" in teile:
                await self._bestellliste_lesen(fehler)
            if "kassenzettel" in teile:
                await self._kassenzettel_lesen(fehler)
            if bereit and "erwartet" in teile and self.sp["erwartet"]:
                meldungen += await self._erwartet_pruefen(fehler)
            if bereit and "belege" in teile:
                meldungen += await self._belege_automatisch(fehler)
            try:
                await self._geraete_melden()
            except quellen.QuellenFehler as err:
                fehler.append(str(err))
                meldungen = []
            await self._rechnen()
            self.stand.update(zeit=dt_util.now().isoformat(timespec="seconds"), laeuft=False, fehler=fehler,
                              grund=grund, meldungen=meldungen[-10:])
            if _abdruck(self.sp) != sp_vorher:  # nur schreiben, wenn sich etwas geändert hat (schont den Speicher)
                self._speichern()
            neu = hand or bool(meldungen) or fehler != fehler_vorher or _abdruck(self.erg) != erg_vorher
            if fehler:
                _LOGGER.info("%s: %s", NAME, "; ".join(fehler))
        if neu:  # Karte und Sensor nur bei Änderungen benachrichtigen
            async_dispatcher_send(self.hass, SIGNAL_NEU)
        return {"ok": not fehler, "fehler": "; ".join(fehler), "text": "; ".join(meldungen), **self._kurz()}

    async def _bestellliste_lesen(self, fehler: list[str]) -> None:
        q = self.quellen["bestellliste"]
        try:
            r = await quellen.bestellungen(self.hass)
        except quellen.QuellenFehler as err:
            q["fehler"] = str(err)
            fehler.append(str(err))
            return
        self.bestellungen = r["zeilen"]
        q.update(da=r["da"], anzahl=len(r["zeilen"]), stand=r["stand"], fehler="")

    async def _kassenzettel_lesen(self, fehler: list[str]) -> None:
        q = self.quellen["kassenzettel"]
        try:
            r = await quellen.kassenzettel(self.hass)
        except quellen.QuellenFehler as err:
            q["fehler"] = str(err)
            fehler.append(str(err))
            return
        self.kassenzettel = r["dokumente"]
        q.update(da=r["da"], anzahl=len(r["dokumente"]), fehler="")
        if r["da"] or not self.kategorien:
            self.kategorien = await quellen.kategorien(self.hass) or self.kategorien

    async def _erwartet_pruefen(self, fehler: list[str]) -> list[str]:
        """Nach „Beleg hochladen“: neue Dokumente in Paperless dem wartenden Eintrag zuordnen."""
        if self.paperless.zugang() is None:
            return []
        try:
            neue = await self.paperless.neueste(30)
        except quellen.QuellenFehler as err:
            fehler.append(str(err))
            return []
        return logik.erwartet_zuordnen(self.sp, neue, dt_util.now().isoformat(timespec="seconds"))

    async def _belege_automatisch(self, fehler: list[str]) -> list[str]:
        """Einträge mit Bestellnummer und ohne Beleg: Paperless nach der Bestellnummer durchsuchen (je Eintrag höchstens
        einmal die Woche) und eindeutige Treffer zuordnen."""
        if self.paperless.zugang() is None:
            return []
        jetzt = dt_util.now()
        zeit = jetzt.isoformat(timespec="seconds")
        grenze = (jetzt - timedelta(days=AUTO_SUCHE_TAGE)).isoformat(timespec="seconds")
        kandidaten = [e for e in self.sp["eintraege"].values()
                      if e["bestellnummer"] and len(e["bestellnummer"]) >= 6 and not e["belege"] and not e["archiviert"]
                      and (not e["beleg_gesucht"] or e["beleg_gesucht"] < grenze)]
        kandidaten.sort(key=lambda e: e["beleg_gesucht"] or "")
        meldungen: list[str] = []
        for e in kandidaten[:AUTO_SUCHE_JE_LAUF]:
            try:
                docs = await self.paperless.suchen({"content__icontains": e["bestellnummer"]}, "bestellnummer", 10)
            except quellen.QuellenFehler as err:
                fehler.append(str(err))
                break
            e["beleg_gesucht"] = zeit
            schon = logik.verknuepft(self.sp, e["bestellnummer"])  # dieselbe Bestellung darf denselben Beleg haben
            wahl = logik.auto_beleg_waehlen(e, [d for d in docs if d["paperless_id"] not in schon])
            if wahl:
                logik.beleg_setzen(self.sp, {"id": e["id"], "aktion": "dazu", **{k: wahl.get(k) for k in (
                    "paperless_id", "titel", "datum", "typ", "korrespondent")}, "von": "auto"}, zeit)
                meldungen.append(f"Beleg „{wahl['titel'] or wahl['paperless_id']}“ → „{e['artikel']}“")
        return meldungen

    async def _rechnen(self) -> None:
        self._rechnung += 1
        nr = self._rechnung
        erg = await self.hass.async_add_executor_job(
            logik.auswerten, copy.deepcopy(self.sp), copy.deepcopy(self.bestellungen),
            copy.deepcopy(self.kassenzettel), dt_util.now().date(), dict(self.kategorien))
        if nr == self._rechnung:  # inzwischen neu gerechnet – das Neuere gilt
            self.erg = erg

    async def _nach_aenderung(self) -> None:
        self._speichern()
        await self._rechnen()
        async_dispatcher_send(self.hass, SIGNAL_NEU)

    def _kurz(self) -> dict[str, Any]:
        z = self.erg.get("zaehler") or {}
        return {k: z.get(k, 0) for k in ("aktiv", "bald", "abgelaufen", "vorschlaege")} | {"stand": self.stand["zeit"]}

    # ------------------------------------------------------------ Ausgaben

    def zaehler(self) -> dict[str, Any]:
        return dict(self.erg.get("zaehler") or {})

    def daten(self, admin: bool = True) -> dict[str, Any]:
        """Alles für die Karte."""
        e = self.erg
        return {
            "version": VERSION, "heute": dt_util.now().date().isoformat(), "stand": self.stand,
            "einstellungen": self.sp["einstellungen"], "eintraege": e.get("eintraege") or [],
            "zaehler": e.get("zaehler") or {}, "vorschlaege": e.get("vorschlaege") or [],
            "naechste": e.get("naechste") or [], "gruppen": e.get("gruppen") or [],
            "kategorien": e.get("kategorien") or [], "arten": ARTEN, "quellen_namen": QUELLEN,
            "beleg_von": BELEG_VON, "quellen": copy.deepcopy(self.quellen),
            "paperless": {"da": self.paperless.zugang() is not None}, "beleg_url": BELEG_URL,
            "assistent": self.hass.services.has_service(ASSISTENT_DOMAIN, "offene_dokumente"),
            "personen": quellen.personen(self.hass), "admin": admin,
            "verworfen": len(self.sp["verworfen"]), "aus_geraeten": self.sp["aus_geraeten"],
        }

    def beleg_erlaubt(self, pid: int, admin: bool) -> bool:
        """Darf der Benutzer diesen Beleg ansehen? Administratoren jeden (auch Treffer der Suche), andere nur Belege
        der Liste – und nur, wenn die Liste nicht auf Administratoren beschränkt ist."""
        if admin:
            return True
        return not self.sp["einstellungen"]["nur_admins"] and pid in logik.verknuepft(self.sp)

    # ------------------------------------------------------------ Dienste

    async def async_dienst(self, name: str, d: dict[str, Any], admin: bool = True) -> dict[str, Any]:
        if name in ("eintrag", "beleg", "vorschlag", "assistent_entscheiden"):
            try:
                await self._geraete_holen()
                erg = await self._dienst(name, d, admin)
                await self._geraete_melden()
            except quellen.QuellenFehler as err:
                await self._nach_aenderung()
                return {"ok": False, "fehler": str(err)}
            return erg
        return await self._dienst(name, d, admin)

    async def _dienst(self, name: str, d: dict[str, Any], admin: bool) -> dict[str, Any]:
        zeit = dt_util.now().isoformat(timespec="seconds")
        if name == "daten":
            return self.daten(admin)
        if name == "aktualisieren":
            return await self.aktualisieren("hand")
        if name == "verbund_suchen":  # peBs-Verbund (ab 1.2.0), nur lesen
            return {"ok": True, "name": VERBUND_NAME, "karte": VERBUND_KARTE,
                    "treffer": logik.verbund_suchen((self.erg or {}).get("eintraege") or [], d.get("bezuege"),
                                                    VERBUND_KARTE)}
        if name == "eintrag_erledigt":  # ab 2.2.0, ruft der peBs Assistent auf
            ziele = d.get("ziele") if isinstance(d.get("ziele"), list) else []
            erg = logik.claude_abhaken(self.sp, self.erg or {}, logik.txt(d.get("ziel"), 160),
                                       logik.txt(d.get("auftrag"), 40), d.get("rueckgaengig") in (True, "true", 1),
                                       [logik.txt(z, 160) for z in ziele[:20]], zeit)
            if erg.pop("geaendert", False):
                await self._nach_aenderung()
            return erg
        if name == "eintrag":
            aktion = logik.txt(d.get("aktion"), 20) or "speichern"
            if aktion == "loeschen" and self.sp["aus_geraeten"]:
                return {"ok": False, "fehler": "Löschen geht in der Geräteverwaltung – die Garantieliste folgt ihr."}
            if aktion == "speichern":
                erg = logik.eintrag_setzen(self.sp, d, zeit)
            else:
                erg = logik.eintrag_aktion(self.sp, logik.txt(d.get("id"), 20), aktion, zeit)
            if erg.get("ok"):
                await self._nach_aenderung()
                if aktion == "speichern":
                    self._anstossen("belege", 5)
            return erg
        if name == "beleg":
            return await self._beleg(d, zeit, admin)
        if name == "belege_suchen":
            if not admin:
                return {"ok": False, "fehler": "In Paperless suchen dürfen nur Administratoren."}
            return await self._belege_suchen(d)
        if name == "vorschlag":
            erg = logik.entscheiden(self.sp, self.erg, "vorschlaege", logik.txt(d.get("key") or d.get("id"), 100),
                                    logik.txt(d.get("aktion"), 20), d.get("werte"), zeit)
            if erg.get("ok"):
                await self._nach_aenderung()
                self._anstossen("belege", 5)
            return erg
        if name == "einstellungen":
            if not admin:
                return {"ok": False, "fehler": "Einstellungen ändern dürfen nur Administratoren."}
            erg = logik.einstellungen_setzen(self.sp, d)
            if erg.get("ok"):
                await self._nach_aenderung()
            return erg
        if name == "diagnose":
            dg = logik.diagnose(self.sp, self.erg)
            dg.update(version=VERSION, stand=self.stand.get("zeit"), fehler=self.stand.get("fehler"),
                      quellen=copy.deepcopy(self.quellen), paperless=self.paperless.zugang() is not None,
                      einstellungen=copy.deepcopy(self.sp["einstellungen"]))
            return dg
        if name == "assistent_offen":
            gruppen = copy.deepcopy(self.erg.get("entscheidungen") or [])
            if not d.get("mit_verworfen"):
                for g in gruppen:
                    g["verworfen"] = []
            return {"ok": True, "name": NAME, "gruppen": gruppen}
        if name == "assistent_entscheiden":
            erg = logik.entscheiden(self.sp, self.erg, logik.txt(d.get("gruppe"), 40), logik.txt(d.get("id"), 100),
                                    logik.txt(d.get("aktion"), 20), d.get("werte"), zeit)
            if erg.get("ok"):
                await self._nach_aenderung()
                self._anstossen("belege", 5)
                return {"ok": True, "text": erg.get("text") or "Gespeichert."}
            return {"ok": False, "fehler": erg.get("fehler") or "Nicht gespeichert."}
        return {"ok": False, "fehler": f"Unbekannter Dienst {name}."}

    async def _beleg(self, d: dict[str, Any], zeit: str, admin: bool) -> dict[str, Any]:
        aktion = logik.txt(d.get("aktion"), 20) or "dazu"
        if aktion == "dazu":
            if not admin:
                return {"ok": False, "fehler": "Belege aus Paperless zuordnen dürfen nur Administratoren."}
            pid = logik.ganz_sauber(d.get("paperless_id"), 1, 10**12)
            if pid is not None and not logik.txt(d.get("titel")):
                try:  # Titel, Datum und Art aus Paperless (z. B. wenn nur die Kennung eingetippt wurde)
                    a = await self.paperless.angaben(pid)
                    d = {**d, **{k: a[k] for k in ("titel", "datum", "typ", "korrespondent")}}
                except quellen.QuellenFehler as err:
                    return {"ok": False, "fehler": str(err)}
        erg = logik.beleg_setzen(self.sp, d, zeit)
        if erg.get("ok"):
            await self._nach_aenderung()
            if aktion == "erwarten":
                self._anstossen("assistent", 60)
        return erg

    async def _belege_suchen(self, d: dict[str, Any]) -> dict[str, Any]:
        """Passende Dokumente in Paperless: über Bestellnummer, Betrag, Händler oder einen Suchtext – geordnet nach
        dem, was passt. Nur lesen."""
        if self.paperless.zugang() is None:
            return {"ok": False, "fehler": "Paperless-ngx ist in Home Assistant nicht eingerichtet."}
        eid = logik.txt(d.get("id"), 20)
        ziel: dict[str, Any] = dict(self.sp["eintraege"].get(eid) or {})
        for k in ("artikel", "haendler", "bestellnummer"):
            if k in d:
                ziel[k] = logik.txt(d[k], 160)
        if "kaufdatum" in d:
            ziel["kaufdatum"] = logik.datum_sauber(d["kaufdatum"])
        if "kaufpreis" in d:
            ziel["kaufpreis"] = logik.zahl_sauber(d["kaufpreis"])
        if "menge" in d:
            ziel["menge"] = logik.ganz_sauber(d["menge"], 1, 999) or 1
        text = logik.txt(d.get("text"), 100)
        gefunden: dict[int, dict[str, Any]] = {}
        gesucht: list[str] = []
        fehler: list[str] = []

        async def mit(params: dict[str, Any], weg: str, beschreibung: str, anzahl: int = 25) -> None:
            try:
                docs = await self.paperless.suchen(params, weg, anzahl)
            except quellen.QuellenFehler as err:
                if str(err) not in fehler:
                    fehler.append(str(err))
                return
            gesucht.append(beschreibung)
            for x in docs:
                alt = gefunden.get(x["paperless_id"])
                if alt is None:
                    gefunden[x["paperless_id"]] = x
                elif weg not in alt["gefunden"]:
                    alt["gefunden"].append(weg)

        if text:
            await mit({"title_content": text}, "text", f"„{text}“", 40)
        else:
            if ziel.get("bestellnummer") and len(ziel["bestellnummer"]) >= 5:
                await mit({"content__icontains": ziel["bestellnummer"]}, "bestellnummer",
                          f"Bestellnummer {ziel['bestellnummer']}")
            preise = [ziel.get("kaufpreis")]
            if (ziel.get("menge") or 1) > 1 and ziel.get("kaufpreis"):
                preise.append(round(ziel["kaufpreis"] / ziel["menge"], 2))
            for preis in preise:
                for s in logik.betrag_schreibweisen(preis)[:2]:
                    await mit({"content__icontains": s}, "betrag", f"Betrag {s}")
            woerter = sorted(logik.woerter(ziel.get("haendler")), key=len, reverse=True)
            if woerter:
                await mit({"correspondent__name__icontains": woerter[0]}, "haendler", f"Absender „{woerter[0]}“")
                await mit({"title__icontains": woerter[0]}, "haendler", f"Titel mit „{woerter[0]}“")
        if d.get("neueste") or not text:
            await mit({"ordering": "-added"}, "neu", "zuletzt hinzugefügt", 10)
        if fehler and not gefunden:
            return {"ok": False, "fehler": "; ".join(fehler)}
        nr = logik.txt(ziel.get("bestellnummer"), 80).casefold()
        belegt = {b["paperless_id"]: e["artikel"] for e in self.sp["eintraege"].values() for b in e["belege"]
                  if e["id"] != eid and not (nr and logik.txt(e.get("bestellnummer"), 80).casefold() == nr)}
        treffer = logik.treffer_bewerten(ziel, list(gefunden.values()), belegt)[:30]
        return {"ok": True, "treffer": treffer, "gesucht": gesucht, "fehler": "; ".join(fehler),
                "hinweis": "" if treffer else "Nichts Passendes in Paperless gefunden."}

    # ------------------------------------------------------------ Wo steht die Karte?

    async def ort(self) -> dict[str, Any]:
        """Wo steht die Karte (für Sprünge aus anderen peBs-Karten)? 10 Minuten gemerkt."""
        if self._orte and time.monotonic() - self._orte_zeit < ORTE_S:
            return self._orte
        gefunden: dict[str, Any] = {}
        try:
            lovelace = self.hass.data.get("lovelace")
            dashboards = getattr(lovelace, "dashboards", None)
            if dashboards is None and isinstance(lovelace, dict):
                dashboards = lovelace.get("dashboards")
            panels = self.hass.data.get("frontend_panels") or {}
            for url_path, dash in list((dashboards or {}).items()):
                try:
                    cfg = await dash.async_load(False)
                except Exception:  # noqa: BLE001 – leeres oder fehlerhaftes Dashboard
                    continue
                if not isinstance(cfg, dict):
                    continue
                basis = url_path or "lovelace"
                panel = panels.get(basis) if isinstance(panels, dict) else None
                dash_titel = str(getattr(panel, "sidebar_title", None) or "").strip() or (
                    "Übersicht" if basis == "lovelace" else basis)
                for nr, ansicht in enumerate(cfg.get("views") or []):
                    if not isinstance(ansicht, dict):
                        continue
                    if any(k["type"] == KARTE_TYP for k in _karten(ansicht)) and "eigen" not in gefunden:
                        name = str(ansicht.get("title") or "").strip()
                        gefunden["eigen"] = {"titel": " › ".join(x for x in (dash_titel, name) if x),
                                             "pfad": f"/{basis}/{ansicht.get('path') or nr}"}
        except Exception:  # noqa: BLE001 – ohne Fundstelle bleibt der Sprung aus
            _LOGGER.debug("%s: Karte in den Dashboards nicht gefunden", NAME, exc_info=True)
        self._orte = gefunden
        self._orte_zeit = time.monotonic()
        return gefunden
