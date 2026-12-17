"""Datum údržby kotle (RR, RM, RD) – čtení i zápis jako v aplikaci EOB PT-WIFI."""

from __future__ import annotations

from datetime import date

from homeassistant.components.date import DateEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SET_SERVICE_DAY, SET_SERVICE_MONTH, SET_SERVICE_YEAR
from .entity import PT32Entity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(PT32ServiceDate(hub) for hub in entry.runtime_data)


class PT32ServiceDate(PT32Entity, DateEntity):
    """Termostat hlásí datum jako rok − 2000, měsíc od nuly a den (26, 02, 08 = 8. 3. 2026)."""

    _attr_translation_key = "service_date"
    _attr_icon = "mdi:wrench-clock"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hub) -> None:
        super().__init__(hub, "service_date")

    @property
    def native_value(self) -> date | None:
        year, month, day = (self._hub.setting(c) for c in (SET_SERVICE_YEAR, SET_SERVICE_MONTH, SET_SERVICE_DAY))
        if year is None or month is None or day is None:
            return None
        try:
            return date(2000 + year, month + 1, day)
        except ValueError:
            return None

    @property
    def available(self) -> bool:
        return self._hub.online and self.native_value is not None

    async def async_set_value(self, value: date) -> None:
        if not 2000 <= value.year <= 2099:
            raise ServiceValidationError("Termostat umí jen roky 2000–2099.")
        await self._async_guard(self._hub.async_write_service_date(value))
