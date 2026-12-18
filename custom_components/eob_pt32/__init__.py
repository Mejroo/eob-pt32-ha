"""Elektrobock PT32 WiFi – termostat přes cloud Elektrobock."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval

from .const import BOILER_POLL_SECONDS, CONF_RECORD, DOMAIN, POLL_SECONDS, RECORD_FILE, SLOW_POLL_SECONDS
from .hub import AuthError, PT32Hub, async_fetch_devices
from .zaznam import Recorder

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.CLIMATE,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.DATE,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    try:
        devices = await async_fetch_devices(hass, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    except AuthError as err:
        raise ConfigEntryError("Špatné přihlašovací údaje k účtu Elektrobock") from err
    except Exception as err:  # noqa: BLE001 – server nedostupný, HA zkusí znovu
        raise ConfigEntryNotReady(str(err)) from err

    recorder = Recorder(hass.config.path(RECORD_FILE)) if entry.options.get(CONF_RECORD) else None
    if recorder:
        _LOGGER.info("PT32: diagnostický záznam komunikace se ukládá do %s", recorder.path)
    hubs = [PT32Hub(hass, d, recorder) for d in devices]
    registry = dr.async_get(hass)
    for hub in hubs:
        await hub.async_start()
        entry.async_on_unload(hub.add_listener(_firmware_updater(registry, entry, hub)))
    entry.runtime_data = hubs

    # @callback: bez něj HA spustí funkci ve vlákně executoru a notify() by zapisovalo stav entit mimo smyčku.
    @callback
    def _poll(_now) -> None:
        for hub in hubs:
            hub.request_state()
            # Bez odpovědi se entity samy neobnoví; přepočítá se dostupnost a spojení.
            hub.notify()

    @callback
    def _poll_boiler(_now) -> None:
        for hub in hubs:
            hub.request_boiler_hours()

    async def _poll_slow(_now) -> None:
        # Nastavení, hodiny a programy z termostatu, název termostatu z účtu (přejmenování v aplikaci).
        for hub in hubs:
            hub.request_settings()
            hub.sync_clock()
            await hub.async_request_network()
            await hub.async_request_programs()
        try:
            fresh = await async_fetch_devices(hass, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("PT32: název z účtu se nepodařilo načíst: %s", err)
            return
        for device in fresh:
            hub = next((h for h in hubs if h.device_id == device["deviceId"]), None)
            name = device.get("name")
            if hub is None or not name or name == hub.name:
                continue
            hub.name = name
            if entry_device := _device(registry, entry, hub):
                registry.async_update_device(entry_device.id, name=name)

    entry.async_on_unload(async_track_time_interval(hass, _poll, timedelta(seconds=POLL_SECONDS)))
    entry.async_on_unload(async_track_time_interval(hass, _poll_boiler, timedelta(seconds=BOILER_POLL_SECONDS)))
    entry.async_on_unload(async_track_time_interval(hass, _poll_slow, timedelta(seconds=SLOW_POLL_SECONDS)))
    # Změna voleb (zapnutí záznamu) integraci znovu načte.
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _device(registry: dr.DeviceRegistry, entry: ConfigEntry, hub: PT32Hub) -> dr.DeviceEntry | None:
    # async_get_device(identifiers=…) je od HA 2026 zastaralé; hledá se mezi zařízeními této integrace.
    identifier = (DOMAIN, str(hub.device_id))
    return next(
        (d for d in dr.async_entries_for_config_entry(registry, entry.entry_id) if identifier in d.identifiers),
        None,
    )


def _firmware_updater(registry: dr.DeviceRegistry, entry: ConfigEntry, hub: PT32Hub):
    """Promítne verzi firmwaru z termostatu do registru zařízení."""

    def _update() -> None:
        version = hub.firmware_version
        device = _device(registry, entry, hub)
        if version and device and device.sw_version != version:
            registry.async_update_device(device.id, sw_version=version)

    return _update


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for hub in entry.runtime_data:
            await hub.async_stop()
    return unloaded
