"""Přidání termostatu: přihlášení účtem z aplikace EOB PT-WIFI. Volby: diagnostický záznam."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback

from .const import CONF_RECORD, DOMAIN
from .hub import AuthError, async_fetch_devices

SCHEMA = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str})


class PT32ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PT32OptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                devices = await async_fetch_devices(self.hass, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            except AuthError:
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                if not devices:
                    errors["base"] = "no_devices"
                else:
                    await self.async_set_unique_id(user_input[CONF_USERNAME].lower())
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title="Elektrobock PT32", data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)


class PT32OptionsFlow(OptionsFlow):
    """Volby integrace: diagnostický záznam komunikace."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})
        schema = vol.Schema(
            {vol.Required(CONF_RECORD, default=self.config_entry.options.get(CONF_RECORD, False)): bool}
        )
        return self.async_show_form(step_id="init", data_schema=schema)
