"""Attrappen der benötigten Home-Assistant-Schnittstellen für Tests ohne Home Assistant.

Nachgebildet ist nur, was die Integration nutzt. Ob die echte Home-Assistant-API genau so aussieht, prüfen diese Tests
nicht – dafür läuft die Integration in Home Assistant selbst (Logs prüfen).
"""

from __future__ import annotations

import asyncio
import copy
import inspect
import sys
import types
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum, StrEnum
from typing import Any
from zoneinfo import ZoneInfo

ZEITZONE = ZoneInfo("Europe/Berlin")


class Uhr:
    def __init__(self) -> None:
        self.jetzt = datetime(2026, 12, 17, 10, 0, tzinfo=ZEITZONE)

    def utcnow(self) -> datetime:
        return self.jetzt.astimezone(UTC)

    def now(self) -> datetime:
        return self.jetzt.astimezone(ZEITZONE)

    def stellen(self, wert: datetime) -> None:
        self.jetzt = wert


UHR = Uhr()


def _modul(name: str, **inhalt: Any) -> types.ModuleType:
    modul = sys.modules.get(name) or types.ModuleType(name)
    for schluessel, wert in inhalt.items():
        setattr(modul, schluessel, wert)
    sys.modules[name] = modul
    if "." in name:
        eltern, _, kurz = name.rpartition(".")
        setattr(_modul(eltern), kurz, modul)
    else:
        modul.__path__ = []  # type: ignore[attr-defined]
    return modul


# ---------------------------------------------------------------- voluptuous


class Marker:
    def __init__(self, schema: str, default: Any = None) -> None:
        self.schema = schema
        self.default = default

    def __hash__(self) -> int:
        return hash(self.schema)

    def __eq__(self, anderes: object) -> bool:
        return str(anderes) == self.schema if not isinstance(anderes, Marker) else anderes.schema == self.schema

    def __str__(self) -> str:
        return self.schema


class Required(Marker):
    pass


class Optional(Marker):
    pass


class Schema:
    def __init__(self, schema: dict[Any, Any], extra: Any = None) -> None:
        self.schema = schema
        self.extra = extra

    def __call__(self, daten: Any) -> Any:
        return daten


# ---------------------------------------------------------------- Home Assistant


def callback(funktion: Callable[..., Any]) -> Callable[..., Any]:
    funktion._hass_callback = True  # type: ignore[attr-defined]
    return funktion


class SupportsResponse(StrEnum):
    NONE = "none"
    OPTIONAL = "optional"
    ONLY = "only"


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class Unauthorized(HomeAssistantError):
    def __init__(self, context: Any = None, **_: Any) -> None:
        super().__init__("Unauthorized")
        self.context = context


@dataclass
class ServiceCall:
    domain: str
    service: str
    data: dict[str, Any]
    context: Any = None

    def __post_init__(self) -> None:
        if self.context is None:
            self.context = types.SimpleNamespace(user_id=None)


class Dienste:
    def __init__(self, hass: FakeHass) -> None:
        self.hass = hass
        self.liste: dict[tuple[str, str], tuple[Callable[..., Any], Any]] = {}
        self.aufrufe: list[tuple[str, str, dict[str, Any]]] = []

    def has_service(self, domain: str, dienst: str) -> bool:
        return (domain, dienst) in self.liste

    def async_register(self, domain: str, dienst: str, funktion: Callable[..., Any], schema: Any = None,
                       supports_response: Any = None) -> None:
        self.liste[(domain, dienst)] = (funktion, supports_response)

    async def async_call(self, domain: str, dienst: str, daten: dict[str, Any] | None = None, blocking: bool = False,
                         context: Any = None, return_response: bool = False, benutzer: str | None = None) -> Any:
        if (domain, dienst) not in self.liste:
            raise HomeAssistantError(f"Dienst {domain}.{dienst} fehlt")
        self.aufrufe.append((domain, dienst, copy.deepcopy(daten or {})))
        funktion, _ = self.liste[(domain, dienst)]
        kontext = context if context is not None else types.SimpleNamespace(user_id=benutzer)
        ergebnis = funktion(ServiceCall(domain, dienst, dict(daten or {}), kontext))
        if inspect.isawaitable(ergebnis):
            ergebnis = await ergebnis
        return copy.deepcopy(ergebnis) if return_response else None


class Bus:
    def __init__(self) -> None:
        self.hoerer: dict[str, list[Callable[..., Any]]] = {}

    def async_listen(self, art: str, rueckruf: Callable[..., Any]) -> Callable[[], None]:
        self.hoerer.setdefault(art, []).append(rueckruf)
        return lambda: self.hoerer[art].remove(rueckruf)

    def async_fire(self, art: str, daten: dict[str, Any] | None = None) -> None:
        for r in list(self.hoerer.get(art, [])):
            r(types.SimpleNamespace(event_type=art, data=daten or {}))


class ConfigEntryState(Enum):
    LOADED = "loaded"
    NOT_LOADED = "not_loaded"


class ConfigEntry:
    def __init__(self, hass: FakeHass | None = None, options: dict[str, Any] | None = None,
                 entry_id: str = "eintrag1") -> None:
        self.entry_id = entry_id
        self.options = options or {}
        self.data: dict[str, Any] = {}
        self.state = ConfigEntryState.LOADED
        self.runtime_data: Any = None
        self.entfernen: list[Callable[[], Any]] = []

    def __class_getitem__(cls, _: Any) -> type[ConfigEntry]:
        return cls

    def async_on_unload(self, funktion: Callable[[], Any]) -> None:
        self.entfernen.append(funktion)


class Eintraege:
    def __init__(self) -> None:
        self.eintraege: dict[str, list[ConfigEntry]] = {}

    def async_entries(self, domain: str) -> list[ConfigEntry]:
        return self.eintraege.get(domain, [])

    async def async_forward_entry_setups(self, entry: ConfigEntry, plattformen: list[Any]) -> None:
        return None

    async def async_unload_platforms(self, entry: ConfigEntry, plattformen: list[Any]) -> bool:
        return True


class Http:
    def __init__(self) -> None:
        self.pfade: list[Any] = []
        self.ansichten: list[Any] = []

    async def async_register_static_paths(self, pfade: list[Any]) -> None:
        self.pfade += pfade

    def register_view(self, ansicht: Any) -> None:
        self.ansichten.append(ansicht)


class HomeAssistantView:
    url = ""
    name = ""
    requires_auth = True


class WebResponse:
    def __init__(self, *, status: int = 200, text: str = "", body: bytes | None = None, content_type: str = "",
                 headers: dict[str, str] | None = None) -> None:
        self.status = status
        self.text = text
        self.body = body
        self.content_type = content_type
        self.headers = headers or {}


@dataclass
class Zustand:
    entity_id: str
    attributes: dict[str, Any]

    @property
    def name(self) -> str:
        return str(self.attributes.get("friendly_name") or self.entity_id)


class Zustaende:
    def __init__(self) -> None:
        self.liste: list[Zustand] = []

    def async_all(self, domain: str | None = None) -> list[Zustand]:
        return [z for z in self.liste if domain is None or z.entity_id.startswith(f"{domain}.")]


class Auth:
    def __init__(self) -> None:
        self.benutzer: dict[str, Any] = {}

    async def async_get_user(self, user_id: str) -> Any:
        return self.benutzer.get(user_id)


class FakeHass:
    def __init__(self) -> None:
        self.auth = Auth()
        self.services = Dienste(self)
        self.bus = Bus()
        self.data: dict[str, Any] = {}
        self.config_entries = Eintraege()
        self.http = Http()
        self.states = Zustaende()
        self.speicher: dict[str, Any] = {}
        self.extra_js: list[str] = []
        self.geplant: list[tuple[float, Callable[..., Any]]] = []
        self.aufgaben: list[asyncio.Task[Any]] = []

    async def async_add_executor_job(self, funktion: Callable[..., Any], *args: Any) -> Any:
        return funktion(*args)

    def async_create_task(self, koroutine: Any) -> asyncio.Task[Any]:
        t = asyncio.get_event_loop().create_task(koroutine)
        self.aufgaben.append(t)
        return t

    async def warten(self) -> None:
        while self.aufgaben:
            await self.aufgaben.pop(0)


class Store:
    def __init__(self, hass: FakeHass, version: int, schluessel: str) -> None:
        self.hass = hass
        self.schluessel = schluessel

    async def async_load(self) -> Any:
        return copy.deepcopy(self.hass.speicher.get(self.schluessel))

    def async_delay_save(self, funktion: Callable[[], Any], verzoegerung: float = 0) -> None:
        self.hass.speicher[self.schluessel] = copy.deepcopy(funktion())

    async def async_save(self, daten: Any) -> None:
        self.hass.speicher[self.schluessel] = copy.deepcopy(daten)


_SIGNALE: dict[str, list[Callable[..., Any]]] = {}


def async_dispatcher_send(hass: FakeHass, signal: str, *args: Any) -> None:
    for r in list(_SIGNALE.get(signal, [])):
        r(*args)


def async_dispatcher_connect(hass: FakeHass, signal: str, rueckruf: Callable[..., Any]) -> Callable[[], None]:
    _SIGNALE.setdefault(signal, []).append(rueckruf)

    def weg() -> None:
        if rueckruf in _SIGNALE.get(signal, []):
            _SIGNALE[signal].remove(rueckruf)

    return weg


def async_call_later(hass: FakeHass, verzoegerung: float, aktion: Callable[..., Any]) -> Callable[[], None]:
    eintrag = (verzoegerung, aktion)
    hass.geplant.append(eintrag)

    def abbrechen() -> None:
        if eintrag in hass.geplant:
            hass.geplant.remove(eintrag)

    return abbrechen


def async_track_time_interval(hass: FakeHass, aktion: Callable[..., Any], intervall: timedelta) -> Callable[[], None]:
    return lambda: None


def add_extra_js_url(hass: FakeHass, url: str) -> None:
    hass.extra_js.append(url)


def remove_extra_js_url(hass: FakeHass, url: str) -> None:
    if url in hass.extra_js:
        hass.extra_js.remove(url)


@dataclass
class StaticPathConfig:
    url_path: str
    path: str
    cache_headers: bool = True


class FlowHandler:
    def async_show_form(self, *, step_id: str, data_schema: Any = None, errors: Any = None) -> dict[str, Any]:
        return {"type": "form", "step_id": step_id, "errors": errors or {}}

    def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
        return {"type": "create_entry", "title": title, "data": data}

    def async_abort(self, *, reason: str) -> dict[str, Any]:
        return {"type": "abort", "reason": reason}


class ConfigFlow(FlowHandler):
    vorhanden: list[Any] = []

    def __init_subclass__(cls, domain: str | None = None, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls.domain = domain

    def _async_current_entries(self) -> list[Any]:
        return list(self.vorhanden)


class Entity:
    hass: Any = None

    def async_on_remove(self, funktion: Callable[[], None]) -> None:
        pass

    def async_write_ha_state(self) -> None:
        pass


class SensorEntity(Entity):
    pass


class Platform(StrEnum):
    SENSOR = "sensor"


class DeviceEntryType(StrEnum):
    SERVICE = "service"


def DeviceInfo(**werte: Any) -> dict[str, Any]:  # noqa: N802
    return dict(werte)


def _ws_befehl(schema: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def deko(f: Callable[..., Any]) -> Callable[..., Any]:
        f.ws_schema = schema  # type: ignore[attr-defined]
        return f

    return deko


def installieren() -> None:
    """Attrappen als Module registrieren."""
    _modul("voluptuous", Required=Required, Optional=Optional, Schema=Schema, ALLOW_EXTRA="allow_extra")
    _modul("homeassistant")
    _modul("homeassistant.const", Platform=Platform)
    _modul("homeassistant.core", callback=callback, HomeAssistant=FakeHass, ServiceCall=ServiceCall,
           ServiceResponse=dict, SupportsResponse=SupportsResponse)
    _modul("homeassistant.exceptions", HomeAssistantError=HomeAssistantError,
           ServiceValidationError=ServiceValidationError, Unauthorized=Unauthorized)
    _modul("homeassistant.config_entries", ConfigEntry=ConfigEntry, ConfigEntryState=ConfigEntryState,
           ConfigFlow=ConfigFlow, ConfigFlowResult=dict)
    _modul("homeassistant.components")
    _modul("homeassistant.components.frontend", add_extra_js_url=add_extra_js_url,
           remove_extra_js_url=remove_extra_js_url)
    _modul("homeassistant.components.http", StaticPathConfig=StaticPathConfig, HomeAssistantView=HomeAssistantView)
    _modul("aiohttp")
    _modul("aiohttp.web", Response=WebResponse, Request=object, StreamResponse=WebResponse)
    _modul("homeassistant.components.websocket_api", websocket_command=_ws_befehl, async_response=lambda f: f,
           async_register_command=lambda hass, f: hass.data.setdefault("ws", []).append(f),
           event_message=lambda i, d: {"id": i, "event": d}, ActiveConnection=object)
    _modul("homeassistant.components.sensor", SensorEntity=SensorEntity)
    _modul("homeassistant.helpers")
    _modul("homeassistant.helpers.config_validation", config_entry_only_config_schema=lambda d: {"nur": d})
    _modul("homeassistant.helpers.typing", ConfigType=dict)
    _modul("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda hass, verify_ssl=True: None)
    _modul("homeassistant.helpers.storage", Store=Store)
    _modul("homeassistant.helpers.dispatcher", async_dispatcher_send=async_dispatcher_send,
           async_dispatcher_connect=async_dispatcher_connect)
    _modul("homeassistant.helpers.start", async_at_started=lambda hass, aktion: (aktion(hass), lambda: None)[1])
    _modul("homeassistant.helpers.event", async_call_later=async_call_later,
           async_track_time_interval=async_track_time_interval)
    _modul("homeassistant.helpers.entity_platform", AddEntitiesCallback=Callable)
    _modul("homeassistant.helpers.device_registry", DeviceInfo=DeviceInfo, DeviceEntryType=DeviceEntryType)
    _modul("homeassistant.util")
    _modul("homeassistant.util.dt", now=UHR.now, utcnow=UHR.utcnow)
