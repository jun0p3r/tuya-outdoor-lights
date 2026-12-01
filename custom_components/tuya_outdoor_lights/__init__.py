"""Tuya Permanent Outdoor Lights (Per-Bulb) integration."""
from __future__ import annotations

import colorsys
from datetime import timedelta
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    CONF_BULB_COUNT,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_PROTOCOL_VERSION,
    CONF_REVERSE_ORDER,
    DEFAULT_BULB_COUNT,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
)
from .protocol import TuyaOutdoorController

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.LIGHT, Platform.NUMBER, Platform.TEXT]


def _color_to_tuya_hsv(item: dict[str, Any] | list[int]) -> tuple[int, int, int]:
    """Convert RGB [r,g,b] or dict {rgb|hs|hsv, brightness} -> Tuya (H 0-360, S 0-1000, V 0-1000)."""
    if isinstance(item, (list, tuple)) and len(item) == 3:
        r, g, b = [max(0, min(255, int(x))) for x in item]
        if r == 0 and g == 0 and b == 0:
            return (0, 0, 0)
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        return (round(h * 360), round(s * 1000), round(v * 1000))
    if isinstance(item, dict):
        if item.get("off"):
            return (0, 0, 0)
        br = item.get("brightness", 100)
        v_override = max(0, min(1000, round(float(br) * 10)))
        if "rgb" in item:
            h, s, v = _color_to_tuya_hsv(item["rgb"])
            return (h, s, v_override if "brightness" in item else v)
        if "hs" in item:
            h, s = item["hs"]
            return (round(float(h)), round(float(s) * 10), v_override)
        if "hsv" in item:
            h, s, v = item["hsv"]
            return (int(h), int(s), int(v))
    return (0, 1000, 1000)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    ctrl = TuyaOutdoorController(
        hass=hass,
        device_id=entry.data[CONF_DEVICE_ID],
        host=entry.data[CONF_HOST],
        local_key=entry.data[CONF_LOCAL_KEY],
        protocol_version=entry.data.get(CONF_PROTOCOL_VERSION, DEFAULT_PROTOCOL_VERSION),
        bulb_count=entry.data.get(CONF_BULB_COUNT, DEFAULT_BULB_COUNT),
        reverse_order=bool(entry.options.get(CONF_REVERSE_ORDER, False)),
    )
    await ctrl.async_refresh()
    hass.data[DOMAIN][entry.entry_id] = ctrl

    async def _on_options_updated(hass: HomeAssistant, updated_entry: ConfigEntry) -> None:
        ctrl.reverse_order = bool(updated_entry.options.get(CONF_REVERSE_ORDER, False))

    entry.async_on_unload(entry.add_update_listener(_on_options_updated))

    async def _poll(_now) -> None:
        await ctrl.async_refresh()

    unsub_poll = async_track_time_interval(hass, _poll, timedelta(seconds=60))
    entry.async_on_unload(unsub_poll)
    entry.async_on_unload(ctrl.close)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _register_services(hass)
    return True


def _get_controller(hass: HomeAssistant, device_id: str | None) -> TuyaOutdoorController:
    ctrls: dict[str, TuyaOutdoorController] = hass.data.get(DOMAIN, {})
    if device_id:
        for c in ctrls.values():
            if c.device_id == device_id:
                return c
    if not ctrls:
        raise ValueError("No Tuya Outdoor Lights device configured")
    return next(iter(ctrls.values()))


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, "set_pattern"):
        return

    async def handle_set_pattern(call: ServiceCall) -> None:
        ctrl = _get_controller(hass, call.data.get("device_id"))
        fill_raw = call.data.get("fill")
        fill_hsv = _color_to_tuya_hsv(fill_raw) if fill_raw is not None else None
        rep_raw = call.data.get("repeating")
        rep_hsv = [_color_to_tuya_hsv(c) for c in rep_raw] if rep_raw else None
        segs_out = []
        for seg in call.data.get("segments", []):
            h, s, v = _color_to_tuya_hsv(seg)
            segs_out.append(
                {
                    "bulbs": seg["bulbs"],
                    "h": h,
                    "s": s,
                    "v": v,
                    "off": bool(seg.get("off", False)) or v <= 0,
                }
            )
        await ctrl.async_apply_pattern(
            fill_hsv=fill_hsv, segments=segs_out, repeating_hsv=rep_hsv
        )

    async def handle_send_raw_dp(call: ServiceCall) -> None:
        ctrl = _get_controller(hass, call.data.get("device_id"))
        dp = str(call.data["dp"])
        value = call.data["value"]
        await ctrl.async_send_dps({dp: value}, 0.15)

    async def handle_recall_saved_slot(call: ServiceCall) -> None:
        ctrl = _get_controller(hass, call.data.get("device_id"))
        await ctrl.async_recall_saved_slot(int(call.data["slot"]))

    hass.services.async_register(
        DOMAIN,
        "set_pattern",
        handle_set_pattern,
        schema=vol.Schema(
            {
                vol.Optional("device_id"): str,
                vol.Optional("fill"): vol.Any(list, dict),
                vol.Optional("repeating"): list,
                vol.Optional("segments"): list,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        "send_raw_dp",
        handle_send_raw_dp,
        schema=vol.Schema(
            {
                vol.Optional("device_id"): str,
                vol.Required("dp"): vol.Coerce(int),
                vol.Required("value"): vol.Any(str, int, bool),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        "recall_saved_slot",
        handle_recall_saved_slot,
        schema=vol.Schema(
            {
                vol.Optional("device_id"): str,
                vol.Required("slot"): vol.Coerce(int),
            }
        ),
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        ctrl: TuyaOutdoorController = hass.data[DOMAIN].pop(entry.entry_id)
        ctrl.close()
    return unload_ok
