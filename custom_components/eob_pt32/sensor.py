"""Senzory termostatu: doba provozu kotle, firmware a poslední odpověď."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ITEM_CLOCK
from .entity import PT32Entity


# Síťové údaje termostatu (jen čtení): klíč v PT32Hub.network a ikona.
NETWORK_SENSORS = (
    ("ip", "mdi:ip-network"),
    ("mac", "mdi:network-outline"),
    ("ssid", "mdi:wifi"),
    ("port", "mdi:numeric"),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(
        entity
        for hub in entry.runtime_data
        for entity in (
            PT32BoilerHours(hub),
            PT32Firmware(hub),
            PT32LastSeen(hub),
            PT32ClockOffset(hub),
            *(PT32NetworkSensor(hub, key, icon) for key, icon in NETWORK_SENSORS),
        )
    )


class PT32BoilerHours(PT32Entity, SensorEntity):
    _attr_translation_key = "boiler_hours"
    _attr_icon = "mdi:timer-outline"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1

    def __init__(self, hub) -> None:
        super().__init__(hub, "boiler_hours")

    @property
    def available(self) -> bool:
        return self._hub.online and self._hub.boiler_minutes is not None

    @property
    def native_value(self) -> float | None:
        minutes = self._hub.boiler_minutes
        return round(minutes / 60, 2) if minutes is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        minutes = self._hub.boiler_minutes
        return {"hh_mm": f"{minutes // 60}:{minutes % 60:02d}"} if minutes is not None else {}


class PT32Firmware(PT32Entity, SensorEntity):
    _attr_translation_key = "firmware"
    _attr_icon = "mdi:chip"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub) -> None:
        super().__init__(hub, "firmware")

    @property
    def available(self) -> bool:
        return self._hub.firmware_version is not None

    @property
    def native_value(self) -> str | None:
        return self._hub.firmware_version


class PT32LastSeen(PT32Entity, SensorEntity):
    """Čas poslední odpovědi termostatu; dostupný i ve chvíli, kdy termostat neodpovídá."""

    _attr_translation_key = "last_seen"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub) -> None:
        super().__init__(hub, "last_seen")

    @property
    def available(self) -> bool:
        return self._hub.last_seen is not None

    @property
    def native_value(self) -> datetime | None:
        return self._hub.last_seen


class PT32ClockOffset(PT32Entity, SensorEntity):
    """O kolik minut jdou hodiny termostatu napřed (+) nebo pozadu (−) proti HA.

    Program termostatu se řídí jeho vlastními hodinami, takže při odchylce 60 min topí o hodinu dřív.
    """

    _attr_translation_key = "clock_offset"
    _attr_icon = "mdi:clock-alert-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, hub) -> None:
        super().__init__(hub, "clock_offset")

    @property
    def available(self) -> bool:
        return self._hub.online and self._hub.clock_offset is not None

    @property
    def native_value(self) -> int | None:
        return self._hub.clock_offset

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        clock = self._hub.items.get(ITEM_CLOCK)
        if not clock or len(clock) < 6:
            return {}
        return {
            "thermostat_clock": f"20{clock[0]:02d}-{clock[1]:02d}-{clock[2]:02d} {clock[3]:02d}:{clock[4]:02d}:{clock[5]:02d}"
        }


class PT32NetworkSensor(PT32Entity, SensorEntity):
    """IP adresa, MAC, název Wi-Fi a port termostatu, jak je ukazuje obrazovka O zařízení."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub, key: str, icon: str) -> None:
        super().__init__(hub, f"network_{key}")
        self._key = key
        self._attr_translation_key = f"network_{key}"
        self._attr_icon = icon

    @property
    def available(self) -> bool:
        return self._key in self._hub.network

    @property
    def native_value(self) -> str | int | None:
        return self._hub.network.get(self._key)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._key != "ip":
            return {}
        network = self._hub.network
        return {key: network[key] for key in ("netmask", "gateway") if key in network}
