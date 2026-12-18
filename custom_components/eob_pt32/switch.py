"""Přepínače nastavení termostatu: zámek klávesnice, brzký start, sudý/lichý týden, hlídání teploty.

Hodnoty zapisuje stejně jako aplikace EOB PT-WIFI (ověřeno odposlechem).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import NO, SET_EARLY_START, SET_EVEN_ODD_WEEK, SET_LOCK, SET_TEMP_GUARD, YES
from .entity import PT32Entity


@dataclass(frozen=True, kw_only=True)
class PT32SwitchDescription(SwitchEntityDescription):
    code: int
    on: int
    off: int


SWITCHES = (
    # LK: "A" / "N".
    PT32SwitchDescription(key="key_lock", translation_key="key_lock", icon="mdi:lock", code=SET_LOCK, on=YES, off=NO),
    # PZ: 1 / 0 – termostat začne topit dřív, aby byla teplota dosažena v čase programu.
    PT32SwitchDescription(
        key="early_start", translation_key="early_start", icon="mdi:clock-fast", code=SET_EARLY_START, on=1, off=0
    ),
    # LS: "A" / "N" – v sudém týdnu platí program 8, v lichém program 9.
    PT32SwitchDescription(
        key="even_odd_week",
        translation_key="even_odd_week",
        icon="mdi:calendar-week",
        code=SET_EVEN_ODD_WEEK,
        on=YES,
        off=NO,
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(
        [PT32Switch(hub, desc) for hub in entry.runtime_data for desc in SWITCHES]
        + [PT32TempGuardSwitch(hub) for hub in entry.runtime_data]
    )


class PT32Switch(PT32Entity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG
    entity_description: PT32SwitchDescription

    def __init__(self, hub, description: PT32SwitchDescription) -> None:
        super().__init__(hub, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return self._hub.online and self._hub.setting(self.entity_description.code) is not None

    @property
    def is_on(self) -> bool | None:
        raw = self._hub.setting(self.entity_description.code)
        return raw == self.entity_description.on if raw is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        desc = self.entity_description
        await self._async_guard(self._hub.async_write_setting(desc.code, desc.on))

    async def async_turn_off(self, **kwargs: Any) -> None:
        desc = self.entity_description
        await self._async_guard(self._hub.async_write_setting(desc.code, desc.off))


class PT32TempGuardSwitch(PT32Entity, SwitchEntity):
    """Hlídání teploty (TC): zapnuté = mezní teplota × 2, vypnuté = 0.

    Zapnutí zapíše naposledy použitou mezní teplotu (výchozí 15 °C jako v aplikaci).
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "temp_guard"
    _attr_icon = "mdi:thermometer-alert"

    def __init__(self, hub) -> None:
        super().__init__(hub, "temp_guard")

    @property
    def available(self) -> bool:
        return self._hub.online and self._hub.setting(SET_TEMP_GUARD) is not None

    @property
    def is_on(self) -> bool | None:
        raw = self._hub.setting(SET_TEMP_GUARD)
        return raw > 0 if raw is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_guard(self._hub.async_write_setting(SET_TEMP_GUARD, self._hub.temp_guard_last))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_guard(self._hub.async_write_setting(SET_TEMP_GUARD, 0))
