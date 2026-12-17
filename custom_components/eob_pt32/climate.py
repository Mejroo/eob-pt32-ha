"""Termostat PT32 WiFi jako entita climate."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import voluptuous as vol

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    ITEM_CLOCK,
    MODE_AUTO,
    MODE_KEEP_MASK,
    MODE_OFF,
    SET_LOCK,
    SET_TEMP_MAX,
    SET_TEMP_MIN,
    ST_ACTUAL,
    ST_ACTUAL_TENTHS,
    ST_AUTO,
    ST_DESIRED,
    ST_FLAGS,
    ST_PROGRAM,
    ST_STATE,
    STATE_HEATING,
    STATE_OFF,
    TEMP_MAX,
    TEMP_MIN,
    YES,
)
from .entity import PT32Entity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(PT32Climate(hub) for hub in entry.runtime_data)
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "set_vacation",
        {
            vol.Required("start"): cv.datetime,
            vol.Required("end"): cv.datetime,
            vol.Required("temperature"): vol.Coerce(float),
        },
        "async_set_vacation",
    )
    platform.async_register_entity_service("cancel_vacation", {}, "async_cancel_vacation")


class PT32Climate(PT32Entity, ClimateEntity):
    _attr_name = None
    _attr_translation_key = "pt32"
    # HA 2026.12+ čte native_* (staré názvy přestanou fungovat ve 2027.11), starší verze původní
    # názvy. Třída poskytuje oboje, takže HA nic nepřevádí ani nevaruje.
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    # AUTO = program termostatu, HEAT = manual (nastavitelná teplota), OFF = vypnuto.
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, hub) -> None:
        super().__init__(hub, "climate")

    @property
    def min_temp(self) -> float:
        # Rozsah nastavitelné teploty z termostatu (v aplikaci „teplotní rozsah“, např. 10–25 °C).
        raw = self._hub.setting(SET_TEMP_MIN)
        return raw / 2 if raw else TEMP_MIN

    @property
    def max_temp(self) -> float:
        raw = self._hub.setting(SET_TEMP_MAX)
        return raw / 2 if raw else TEMP_MAX

    @property
    def native_current_temperature(self) -> float | None:
        st = self._hub.status
        return st[ST_ACTUAL] + st[ST_ACTUAL_TENTHS] / 10 if st else None

    @property
    def native_target_temperature(self) -> float | None:
        st = self._hub.status
        if not st or self.hvac_mode == HVACMode.OFF:
            return None
        return st[ST_DESIRED] / 2

    current_temperature = native_current_temperature
    target_temperature = native_target_temperature

    @property
    def hvac_mode(self) -> HVACMode | None:
        st = self._hub.status
        if not st:
            return None
        if st[ST_STATE] & STATE_OFF:
            return HVACMode.OFF
        return HVACMode.AUTO if st[ST_AUTO] & 0x01 else HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        st = self._hub.status
        if not st:
            return None
        if st[ST_STATE] & STATE_OFF:
            return HVACAction.OFF
        return HVACAction.HEATING if st[ST_STATE] & STATE_HEATING else HVACAction.IDLE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        st = self._hub.status
        clock = self._hub.items.get(ITEM_CLOCK)
        attrs: dict[str, Any] = {}
        if st:
            attrs["program"] = self._hub.programs.get(st[ST_PROGRAM], st[ST_PROGRAM])
            attrs["raw_status"] = st.hex()
        if (lock := self._hub.setting(SET_LOCK)) is not None:
            attrs["keyboard_locked"] = lock == YES
        if clock and len(clock) >= 6:
            attrs["thermostat_clock"] = f"20{clock[0]:02d}-{clock[1]:02d}-{clock[2]:02d} {clock[3]:02d}:{clock[4]:02d}:{clock[5]:02d}"
        return attrs

    async def _async_write(self, hvac_mode: HVACMode, temperature: float | None = None) -> None:
        st = self._hub.status
        mode_byte = (st[ST_FLAGS] & MODE_KEEP_MASK) if st else 0x20
        if hvac_mode == HVACMode.AUTO:
            mode_byte |= MODE_AUTO
        elif hvac_mode == HVACMode.OFF:
            mode_byte |= MODE_OFF
        if temperature is None:
            temperature = (st[ST_DESIRED] / 2 if st and st[ST_DESIRED] else None) or 20.0
        # Aktivní program se zachová (první bajt zápisu je číslo programu).
        program = st[ST_PROGRAM] if st and st[ST_PROGRAM] else 1
        await self._async_guard(self._hub.async_write_status(program, mode_byte, temperature))

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        # V auto se teplota řídí programem; ruční změna přepne na manual, stejně jako na termostatu.
        await self._async_write(HVACMode.HEAT, float(temperature))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self._async_write(hvac_mode)

    async def async_turn_on(self) -> None:
        await self._async_write(HVACMode.AUTO)

    async def async_turn_off(self) -> None:
        await self._async_write(HVACMode.OFF)

    async def async_set_vacation(self, start: datetime, end: datetime, temperature: float) -> None:
        """Dovolená v termostatu: od–do drží zadanou teplotu, pak se vrátí k programu."""
        start, end = _local(start), _local(end)
        if end <= start:
            raise ServiceValidationError("Konec dovolené musí být po jejím začátku.")
        if end <= dt_util.now():
            raise ServiceValidationError("Konec dovolené už je v minulosti.")
        if not self.min_temp <= temperature <= self.max_temp or (temperature * 2) % 1:
            raise ServiceValidationError(
                f"Teplota musí být v rozsahu {self.min_temp}–{self.max_temp} °C po 0,5 °C."
            )
        await self._async_guard(self._hub.async_set_holiday(start, end, temperature))

    async def async_cancel_vacation(self) -> None:
        await self._async_guard(self._hub.async_cancel_holiday())


def _local(when: datetime) -> datetime:
    # Čas bez časové zóny (z UI nebo automatizace) se bere jako místní čas HA.
    return when.replace(tzinfo=dt_util.get_default_time_zone()) if when.tzinfo is None else dt_util.as_local(when)
