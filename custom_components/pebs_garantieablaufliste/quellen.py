"""Quellen: Paperless-ngx (Belege), peBs Bestellliste (Bestellungen), peBs Assistent (Kassenzettel), peBs Einkäufe
(Namen der Kategorien) und die Personen in Home Assistant.

Es werden keine eigenen Zugangsdaten gespeichert – Adresse und Token kommen aus der Paperless-ngx-Integration von
Home Assistant. In Paperless wird nur gelesen (Liste, Suche, Datei für die Ansicht).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from urllib.parse import unquote

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import logik
from .const import (
    ASSISTENT_DOMAIN,
    ASSISTENT_KASSENZETTEL,
    BESTELL_DIENST,
    BESTELL_DOMAIN,
    EINKAUF_DOMAIN,
    EINKAUF_KATEGORIEN,
    GERAETE_DOMAIN,
    MAX_DATEI,
    NAMEN_S,
    PAPERLESS_DOMAIN,
    SUCHE_MAX,
    ZEITLIMIT_S,
)

_LOGGER = logging.getLogger(__name__)
_FELDER = "id,title,created,created_date,added,correspondent,document_type"


class QuellenFehler(Exception):
    """Eine Quelle ist nicht erreichbar oder liefert Unerwartetes."""


# ---------------------------------------------------------------- Paperless-ngx

def paperless_zugang(hass: HomeAssistant) -> dict[str, Any] | None:
    """Adresse und Token aus der Paperless-ngx-Integration (der geladene Eintrag zuerst)."""
    eintraege = sorted(hass.config_entries.async_entries(PAPERLESS_DOMAIN),
                       key=lambda e: e.state is not ConfigEntryState.LOADED)
    for e in eintraege:
        d = dict(e.data or {})
        url = str(d.get("url") or "").strip().rstrip("/")
        token = str(d.get("api_key") or d.get("token") or "").strip()
        if url and token:
            return {"url": url, "token": token, "ssl": bool(d.get("verify_ssl", True))}
    return None


class Paperless:
    """Lesender Zugriff auf Paperless-ngx: Dokumente suchen, Angaben und Datei eines Dokuments."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._namen: dict[str, dict[int, str]] = {}
        self._namen_zeit = 0.0

    def zugang(self) -> dict[str, Any] | None:
        return paperless_zugang(self.hass)

    def _zugang_pflicht(self) -> dict[str, Any]:
        z = self.zugang()
        if z is None:
            raise QuellenFehler("Paperless-ngx ist in Home Assistant nicht eingerichtet (Einstellungen › Geräte & "
                                "Dienste) – dort liegen die Belege.")
        return z

    async def _json(self, pfad: str, params: dict[str, Any] | None = None) -> Any:
        z = self._zugang_pflicht()
        session = async_get_clientsession(self.hass, verify_ssl=z["ssl"])
        url = pfad if pfad.startswith("http") else f"{z['url']}{pfad}"
        try:
            async with asyncio.timeout(ZEITLIMIT_S):
                async with session.get(url, headers={"Authorization": f"Token {z['token']}",
                                                     "Accept": "application/json"}, params=params) as antwort:
                    if antwort.status in (401, 403):
                        raise QuellenFehler(f"Paperless lehnt den Zugang ab ({antwort.status}) – Token in der "
                                            "Paperless-ngx-Integration prüfen.")
                    if antwort.status == 404:
                        raise QuellenFehler("Das Dokument gibt es in Paperless nicht (mehr).")
                    if antwort.status >= 400:
                        raise QuellenFehler(f"Paperless antwortet mit Fehler {antwort.status}.")
                    return await antwort.json(content_type=None)
        except TimeoutError as err:
            raise QuellenFehler("Paperless antwortet nicht.") from err
        except QuellenFehler:
            raise
        except Exception as err:  # noqa: BLE001 – Netzwerkfehler nur melden
            raise QuellenFehler(f"Paperless nicht erreichbar: {err}") from err

    async def namen(self) -> dict[str, dict[int, str]]:
        """Korrespondenten und Dokumenttypen (Kennung → Name), eine Viertelstunde gemerkt."""
        if self._namen and time.monotonic() - self._namen_zeit < NAMEN_S:
            return self._namen
        aus: dict[str, dict[int, str]] = {}
        for art in ("correspondents", "document_types"):
            teil: dict[int, str] = {}
            pfad: str | None = f"/api/{art}/"
            params: dict[str, Any] | None = {"page_size": 1000}
            for _ in range(20):
                if not pfad:
                    break
                daten = await self._json(pfad, params) or {}
                for x in daten.get("results") or []:
                    if x.get("id") is not None:
                        teil[int(x["id"])] = str(x.get("name") or "")
                pfad, params = daten.get("next"), None
            aus[art] = teil
        self._namen, self._namen_zeit = aus, time.monotonic()
        return aus

    def _eintrag(self, x: dict[str, Any], namen: dict[str, dict[int, str]], weg: str = "") -> dict[str, Any]:
        k, t = x.get("correspondent"), x.get("document_type")
        return {
            "paperless_id": int(x["id"]), "titel": str(x.get("title") or "")[:200],
            "datum": str(x.get("created_date") or x.get("created") or "")[:10],
            "hinzugefuegt": str(x.get("added") or ""),
            "korrespondent": namen.get("correspondents", {}).get(int(k), "") if k is not None else "",
            "typ": namen.get("document_types", {}).get(int(t), "") if t is not None else "",
            "gefunden": [weg] if weg else [],
        }

    async def suchen(self, params: dict[str, Any], weg: str = "", anzahl: int = SUCHE_MAX) -> list[dict[str, Any]]:
        """Dokumente zu einem Filter von Paperless (z. B. content__icontains, title_content) – neueste zuerst."""
        namen = await self.namen()
        daten = await self._json("/api/documents/", {"ordering": "-created", **params, "page_size": anzahl,
                                                     "fields": _FELDER}) or {}
        return [self._eintrag(x, namen, weg) for x in daten.get("results") or [] if x.get("id") is not None]

    async def neueste(self, anzahl: int = 25) -> list[dict[str, Any]]:
        """Zuletzt hinzugefügte Dokumente (für „Beleg hochladen“)."""
        return await self.suchen({"ordering": "-added"}, "neu", anzahl)

    async def angaben(self, pid: int) -> dict[str, Any]:
        namen = await self.namen()
        x = await self._json(f"/api/documents/{int(pid)}/", {"fields": _FELDER}) or {}
        if x.get("id") is None:
            raise QuellenFehler("Das Dokument gibt es in Paperless nicht (mehr).")
        return self._eintrag(x, namen)

    async def laden(self, pid: int, art: str = "") -> tuple[bytes, str, str]:
        """Datei: archivierte PDF mit Texterkennung (Standard), Original („original“) oder Vorschaubild („klein“) –
        Inhalt, Typ und Dateiname."""
        z = self._zugang_pflicht()
        session = async_get_clientsession(self.hass, verify_ssl=z["ssl"])
        pfad = f"/api/documents/{int(pid)}/" + ("thumb/" if art == "klein" else "download/")
        params = {"original": "true"} if art == "original" else None
        try:
            async with asyncio.timeout(ZEITLIMIT_S * 2):
                async with session.get(f"{z['url']}{pfad}", params=params,
                                       headers={"Authorization": f"Token {z['token']}"}) as antwort:
                    if antwort.status == 404:
                        raise QuellenFehler("Das Dokument gibt es in Paperless nicht (mehr).")
                    if antwort.status >= 400:
                        raise QuellenFehler(f"Paperless: Datei {pid} nicht abrufbar ({antwort.status}).")
                    inhalt = bytearray()
                    async for stueck in antwort.content.iter_chunked(64 * 1024):
                        inhalt.extend(stueck)
                        if len(inhalt) > MAX_DATEI:
                            raise QuellenFehler("Die Datei ist zu groß für die Ansicht – bitte in Paperless öffnen.")
                    typ = antwort.headers.get("Content-Type", "application/octet-stream")
                    name = ""
                    dispo = antwort.headers.get("Content-Disposition", "")
                    if "filename=" in dispo:
                        name = unquote(dispo.split("filename=")[-1].strip('"; '))
                    return bytes(inhalt), typ, name
        except TimeoutError as err:
            raise QuellenFehler("Paperless antwortet nicht.") from err
        except QuellenFehler:
            raise
        except Exception as err:  # noqa: BLE001
            raise QuellenFehler(f"Paperless nicht erreichbar: {err}") from err


# ---------------------------------------------------------------- andere peBs-Integrationen

async def _dienst(hass: HomeAssistant, domain: str, dienst: str, daten: dict[str, Any]) -> dict[str, Any] | None:
    """Dienst einer anderen Integration mit Antwort – None, wenn es ihn nicht gibt."""
    if not hass.services.has_service(domain, dienst):
        return None
    try:
        async with asyncio.timeout(ZEITLIMIT_S):
            antwort = await hass.services.async_call(domain, dienst, daten, blocking=True, return_response=True)
    except TimeoutError as err:
        raise QuellenFehler(f"{domain}.{dienst} hat nicht rechtzeitig geantwortet.") from err
    except Exception as err:  # noqa: BLE001 – jede Störung der Quelle nur melden
        raise QuellenFehler(f"{domain}.{dienst}: {err}") from err
    return antwort if isinstance(antwort, dict) else {}


async def bestellungen(hass: HomeAssistant) -> dict[str, Any]:
    """Alle Zeilen der peBs Bestellliste (mit Korrekturen) – {da, zeilen, stand}."""
    r = await _dienst(hass, BESTELL_DOMAIN, BESTELL_DIENST, {})
    if r is None:
        return {"da": False, "zeilen": [], "stand": ""}
    if not r.get("ok", True):
        raise QuellenFehler(f"peBs Bestellliste: {r.get('fehler') or 'keine Bestellungen'}")
    zeilen = [z for z in r.get("bestellungen") or [] if isinstance(z, dict)]
    return {"da": True, "zeilen": zeilen, "stand": logik.txt(r.get("stand"), 40)}


async def kassenzettel(hass: HomeAssistant) -> dict[str, Any]:
    """Kassenzettel mit den Positionen, die Claude im peBs Assistenten gelesen hat – {da, dokumente}."""
    r = await _dienst(hass, ASSISTENT_DOMAIN, ASSISTENT_KASSENZETTEL, {})
    if r is None:
        return {"da": False, "dokumente": []}
    return {"da": True, "dokumente": [d for d in r.get("dokumente") or [] if isinstance(d, dict)]}


async def geraete(hass: HomeAssistant) -> dict[str, Any] | None:
    """Einträge aus peBs Geräteverwaltung – {uebernommen, eintraege}; None, wenn es sie (ab 2.0.0) nicht gibt."""
    r = await _dienst(hass, GERAETE_DOMAIN, "garantie_daten", {})
    if r is not None and not r.get("ok"):
        raise QuellenFehler(f"peBs Geräteverwaltung: {r.get('fehler') or 'keine Antwort'}")
    return r


async def geraete_speichern(hass: HomeAssistant, daten: dict[str, Any]) -> None:
    r = await _dienst(hass, GERAETE_DOMAIN, "garantie_speichern", daten)
    if not (r or {}).get("ok"):
        raise QuellenFehler(f"peBs Geräteverwaltung: {(r or {}).get('fehler') or 'nicht gespeichert'}")


async def kategorien(hass: HomeAssistant) -> dict[str, str]:
    """Namen der Kategorien aus peBs Einkäufe (Kennung → Name) – leer ohne peBs Einkäufe."""
    try:
        r = await _dienst(hass, EINKAUF_DOMAIN, EINKAUF_KATEGORIEN, {})
    except QuellenFehler:
        return {}
    aus: dict[str, str] = {}
    for k in (r or {}).get("kategorien") or []:
        if isinstance(k, dict) and k.get("id") and k.get("name"):
            aus[logik.txt(k["id"], 40)] = logik.txt(k["name"], 80)
    return aus


def personen(hass: HomeAssistant) -> list[str]:
    """Namen der Personen in Home Assistant (für „Für wen“)."""
    namen = []
    for s in hass.states.async_all("person"):
        n = logik.txt(s.attributes.get("friendly_name") or s.name, 60)
        if n and n not in namen:
            namen.append(n)
    return sorted(namen, key=str.casefold)
