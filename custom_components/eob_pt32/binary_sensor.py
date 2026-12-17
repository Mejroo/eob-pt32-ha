"""Indikátor sepnutí kotle a spojení s termostatem."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import FLAG_HOLIDAY, ST_FLAGS, ST_STATE, STATE_HEATING
from .entity import PT32Entity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(
        entity for hub in entry.runtime_data for entity in (PT32Boiler(hub), PT32Online(hub), PT32Holiday(hub))
    )


class PT32Boiler(PT32Entity, BinarySensorEntity):
    _attr_translation_key = "boiler"
    _attr_icon = "mdi:fire"

    def __init__(self, hub) -> None:
        super().__init__(hub, "boiler")

    @property
    def is_on(self) -> bool | None:
        st = self._hub.status
        return bool(st[ST_STATE] & STATE_HEATING) if st else None


class PT32Online(PT32Entity, BinarySensorEntity):
    """Termostat odpovídá přes cloud (spojení s brokerem a odpověď za poslední 3 minuty)."""

    _attr_translation_key = "online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub) -> None:
        super().__init__(hub, "online")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self._hub.online


class PT32Holiday(PT32Entity, BinarySensorEntity):
    """Zapnutá dovolená (příznak ve stavu termostatu); termín a teplota v atributech."""

    _attr_translation_key = "vacation"
    _attr_icon = "mdi:palm-tree"

    def __init__(self, hub) -> None:
        super().__init__(hub, "vacation")

    @property
    def is_on(self) -> bool | None:
        st = self._hub.status
        return bool(st[ST_FLAGS] & FLAG_HOLIDAY) if st else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        holiday = self._hub.holiday
        if not holiday:
            return {}
        return {
            "start": holiday["start"].isoformat() if holiday["start"] else None,
            "end": holiday["end"].isoformat() if holiday["end"] else None,
            "temperature": holiday["temperature"],
        }
