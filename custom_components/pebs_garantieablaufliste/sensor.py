"""Sensor: Garantien, die bald ablaufen – Attribute mit den Zahlen der Liste und den nächsten Enden."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAME, SENSOR_ID, SIGNAL_NEU, VERSION


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BaldSensor(entry)])


class BaldSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:shield-alert-outline"
    _attr_native_unit_of_measurement = "Garantien"
    _unrecorded_attributes = frozenset({"naechste", "stand", "version", "wert_aktiv"})

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_bald"
        self.entity_id = SENSOR_ID
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=NAME,
                                            entry_type=DeviceEntryType.SERVICE, sw_version=VERSION,
                                            manufacturer="peBs")

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_NEU, self._neu))

    @callback
    def _neu(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> int | None:
        kern = getattr(self._entry, "runtime_data", None)
        if kern is None or not kern.erg:
            return None
        return int(kern.zaehler().get("bald", 0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        kern = getattr(self._entry, "runtime_data", None)
        if kern is None:
            return {}
        z = kern.zaehler()
        return {
            "aktiv": int(z.get("aktiv", 0)), "abgelaufen": int(z.get("abgelaufen", 0)),
            "ohne_ende": int(z.get("offen", 0)), "ohne_beleg": int(z.get("ohne_beleg", 0)),
            "vorschlaege": int(z.get("vorschlaege", 0)), "wert_aktiv": z.get("wert_aktiv", 0),
            "naechstes_ende": ((kern.erg.get("naechste") or [{}])[0]).get("ende"),
            "naechste": kern.erg.get("naechste") or [], "stand": kern.stand.get("zeit"), "version": VERSION,
        }
