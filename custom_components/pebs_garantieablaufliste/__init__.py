"""peBs Garantieablaufliste – alles, was Garantie hat: Gerät, Kaufpreis, Kaufdatum, gekauft bei, Beginn, Ende und
Dauer der Garantie, dazu der Kassenzettel bzw. die Rechnung aus Paperless zum Ansehen.

Ab 2.0.0 entsteht die Liste aus peBs Geräteverwaltung: Kaufdaten und Garantie stehen dort am Gerät, hier wird nur
gezeigt und erinnert. Vorschläge werden dort zu Geräten: Bestellungen aus peBs Bestellliste und Kassenzettel, die
Claude im peBs Assistenten gelesen hat. Entschieden wird im Assistenten unter „Zu entscheiden“ (Garantie eintragen?,
Garantie läuft bald ab). Belege kommen aus Paperless-ngx (Zugang der Paperless-ngx-Integration, nur lesend) – über die
Bestellnummer von selbst, über die Suche in der Karte oder nach dem Hochladen im Assistenten. Angesehen werden sie über
Home Assistant (``/api/pebs_garantieablaufliste/beleg/<Kennung>``), also auch unterwegs ohne VPN. Karte
``custom:pebs-garantieablaufliste-karte`` (wird automatisch geladen), Sensor ``sensor.pebs_garantieablaufliste``
(Garantien, die bald ablaufen).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType

from .const import (
    BELEG_URL,
    DIENSTE,
    DOMAIN,
    KARTE_URL,
    NAME,
    NUR_ANTWORT,
    SIGNAL_NEU,
    STATIC_URL,
    WS_ABO,
    WS_ORT,
)
from .kern import Kern
from .quellen import QuellenFehler

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
# Geprüft wird im Kern (Karte und peBs Assistent schicken Texte und Zahlen gemischt)
_DIENST_SCHEMA = vol.Schema({}, extra=vol.ALLOW_EXTRA)

type GarantieConfigEntry = ConfigEntry[Kern]


def _geladen(hass: HomeAssistant) -> Kern | None:
    for eintrag in hass.config_entries.async_entries(DOMAIN):
        if eintrag.state is ConfigEntryState.LOADED:
            return eintrag.runtime_data
    return None


async def _benutzer(hass: HomeAssistant, call: ServiceCall) -> tuple[Kern, bool]:
    """Kern und ob der Aufrufer Administrator ist. Ist „nur Administratoren“ eingestellt, dürfen andere Benutzer die
    Dienste nicht nutzen. Aufrufe ohne Benutzer (Automationen, andere Integrationen) gelten als Administrator."""
    kern = _geladen(hass)
    if kern is None:
        raise ServiceValidationError(f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
    if not call.context.user_id:
        return kern, True
    benutzer = await hass.auth.async_get_user(call.context.user_id)
    admin = bool(benutzer and benutzer.is_admin)
    if kern.sp["einstellungen"]["nur_admins"] and not admin:
        raise Unauthorized(context=call.context)
    return kern, admin


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste, Websocket-Befehle und die Beleg-Ansicht einmalig anmelden (sie greifen auf den geladenen Eintrag zu)."""

    async def _ausfuehren(call: ServiceCall) -> ServiceResponse:
        kern, admin = await _benutzer(hass, call)
        return await kern.async_dienst(call.service, dict(call.data), admin)

    for name in DIENSTE:
        hass.services.async_register(
            DOMAIN, name, _ausfuehren, schema=_DIENST_SCHEMA,
            supports_response=SupportsResponse.ONLY if name in NUR_ANTWORT else SupportsResponse.OPTIONAL,
        )
    websocket_api.async_register_command(hass, ws_ort)
    websocket_api.async_register_command(hass, ws_abonnieren)
    hass.http.register_view(BelegAnsicht(hass))
    return True


@websocket_api.websocket_command({vol.Required("type"): WS_ORT})
@websocket_api.async_response
async def ws_ort(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
    """Wo steht die Karte (Dashboard-Pfad und Name)? Für den Sprung aus anderen peBs-Karten."""
    kern = _geladen(hass)
    if kern is None:
        connection.send_error(msg["id"], "nicht_geladen", f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
        return
    eigen = (await kern.ort()).get("eigen") or {}
    connection.send_result(msg["id"], {"pfad": eigen.get("pfad") or "", "titel": eigen.get("titel") or ""})


@websocket_api.websocket_command({vol.Required("type"): WS_ABO})
@callback
def ws_abonnieren(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
    """Meldet der Karte jede Änderung (ohne Inhalt – die Karte holt die Daten dann über den Dienst)."""

    @callback
    def neu() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"neu": True}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_NEU, neu)
    connection.send_result(msg["id"])


def _ascii(name: str) -> str:
    return "".join(z if 32 <= ord(z) < 127 and z not in '"\\' else "_" for z in name)[:120]


class BelegAnsicht(HomeAssistantView):
    """GET: Beleg (Kassenzettel, Rechnung) aus Paperless über Home Assistant – auch unterwegs ohne VPN, obwohl Paperless
    nur zu Hause erreichbar ist. ?art=original: die Originaldatei, ?art=klein: Vorschaubild. Administratoren sehen jedes
    Dokument (auch Treffer der Suche), andere Benutzer nur Belege der Liste."""

    url = BELEG_URL + "/{pid}"
    name = f"api:{DOMAIN}:beleg"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, pid: str) -> web.StreamResponse:
        kern = _geladen(self.hass)
        benutzer = request.get("hass_user")
        if kern is None or benutzer is None:
            return web.Response(status=403, text="Nicht erlaubt")
        if not pid.isdigit() or len(pid) > 12:
            return web.Response(status=404, text="Dokument nicht gefunden")
        if not kern.beleg_erlaubt(int(pid), bool(benutzer.is_admin)):
            return web.Response(status=403, text="Nicht erlaubt")
        art = request.query.get("art", "")
        try:
            inhalt, typ, name = await kern.paperless.laden(int(pid), art if art in ("original", "klein") else "")
        except QuellenFehler as err:
            return web.Response(status=502, text=str(err))
        kopf = {"Cache-Control": "private, max-age=86400" if art == "klein" else "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'inline; filename="{_ascii(name or f"beleg-{pid}.pdf")}"'}
        return web.Response(body=inhalt, content_type=typ.split(";")[0].strip() or "application/octet-stream",
                            headers=kopf)


async def async_setup_entry(hass: HomeAssistant, entry: GarantieConfigEntry) -> bool:
    kern = Kern(hass, entry)
    await kern.async_laden()
    entry.runtime_data = kern
    entry.async_on_unload(kern.async_stop)
    await _karte_anmelden(hass)
    entry.async_on_unload(lambda: _karte_abmelden(hass))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await kern.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GarantieConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _karte_anmelden(hass: HomeAssistant) -> None:
    """Karte (und pdf.js für die Belege) ausliefern und auf allen Dashboards laden – keine Dashboard-Ressource nötig."""
    merker = hass.data.setdefault(DOMAIN, {})
    if not merker.get("statisch"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
        )
        merker["statisch"] = True
    frontend.add_extra_js_url(hass, KARTE_URL)
    merker["karte"] = True


def _karte_abmelden(hass: HomeAssistant) -> None:
    merker = hass.data.setdefault(DOMAIN, {})
    if merker.pop("karte", False):
        frontend.remove_extra_js_url(hass, KARTE_URL)
