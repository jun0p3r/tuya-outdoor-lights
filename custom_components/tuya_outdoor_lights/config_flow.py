"""Config flow and options flow for Tuya Permanent Outdoor Lights (Per-Bulb)."""
from __future__ import annotations

import logging
from typing import Any

import tinytuya
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_BULB_COUNT,
    CONF_CREATE_BULB_ENTITIES,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_PROTOCOL_VERSION,
    CONF_REVERSE_ORDER,
    DEFAULT_BULB_COUNT,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
    DP_PIXEL_COUNT,
)
from .protocol import _is_powercut_empty_status

_LOGGER = logging.getLogger(__name__)


def _probe_device(
    device_id: str, host: str, local_key: str, version: float
) -> dict[str, Any]:
    dev = tinytuya.Device(device_id, host, local_key, version=float(version))
    dev.set_socketTimeout(3.0)
    dev.set_socketRetryLimit(1)
    try:
        res = dev.status()
    finally:
        dev.close()
    if isinstance(res, dict) and "dps" in res and res["dps"]:
        return res["dps"]
    if _is_powercut_empty_status(res):
        return {}
    raise ConnectionError(f"Device did not return datapoints: {res}")


class TuyaOutdoorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tuya Permanent Outdoor Lights."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return TuyaOutdoorOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                dps = await self.hass.async_add_executor_job(
                    _probe_device,
                    user_input[CONF_DEVICE_ID].strip(),
                    user_input[CONF_HOST].strip(),
                    user_input[CONF_LOCAL_KEY].strip(),
                    float(user_input[CONF_PROTOCOL_VERSION]),
                )
            except Exception as err:
                _LOGGER.error("Connection probe failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                detected_bulbs = int(dps.get(DP_PIXEL_COUNT, user_input[CONF_BULB_COUNT]))
                data = {
                    CONF_DEVICE_ID: user_input[CONF_DEVICE_ID].strip(),
                    CONF_HOST: user_input[CONF_HOST].strip(),
                    CONF_LOCAL_KEY: user_input[CONF_LOCAL_KEY].strip(),
                    CONF_PROTOCOL_VERSION: float(user_input[CONF_PROTOCOL_VERSION]),
                    CONF_BULB_COUNT: detected_bulbs,
                    CONF_CREATE_BULB_ENTITIES: bool(
                        user_input[CONF_CREATE_BULB_ENTITIES]
                    ),
                }
                await self.async_set_unique_id(data[CONF_DEVICE_ID])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Outdoor Lights ({data[CONF_HOST]})",
                    data=data,
                    options={CONF_REVERSE_ORDER: bool(user_input.get(CONF_REVERSE_ORDER, False))},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=""): str,
                vol.Required(CONF_DEVICE_ID, default=""): str,
                vol.Required(CONF_LOCAL_KEY, default=""): str,
                vol.Required(
                    CONF_PROTOCOL_VERSION, default=DEFAULT_PROTOCOL_VERSION
                ): vol.Coerce(float),
                vol.Required(CONF_BULB_COUNT, default=DEFAULT_BULB_COUNT): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=120)
                ),
                vol.Required(CONF_CREATE_BULB_ENTITIES, default=True): bool,
                vol.Optional(CONF_REVERSE_ORDER, default=False): bool,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class TuyaOutdoorOptionsFlow(config_entries.OptionsFlow):
    """Options flow for Tuya Permanent Outdoor Lights."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_rev = bool(self._entry.options.get(CONF_REVERSE_ORDER, False))
        schema = vol.Schema(
            {
                vol.Optional(CONF_REVERSE_ORDER, default=current_rev): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
