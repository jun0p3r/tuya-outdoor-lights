"""Light entities (whole string + per-bulb) for Tuya Permanent Outdoor Lights."""
from __future__ import annotations

import colorsys
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_CREATE_BULB_ENTITIES,
    DOMAIN,
    DP_BRIGHT,
    DP_COLOUR,
    DP_SWITCH,
    DP_TEMP,
    DP_WORK_MODE,
    SAVED_SLOTS,
    SCENE_PRESETS,
)
from .protocol import TuyaOutdoorController

MIN_KELVIN = 2700
MAX_KELVIN = 6500


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    controller: TuyaOutdoorController = hass.data[DOMAIN][entry.entry_id]
    entities: list[LightEntity] = [TuyaOutdoorMasterLight(controller, entry)]
    if entry.data.get(CONF_CREATE_BULB_ENTITIES, True):
        for idx in range(1, controller.bulb_count + 1):
            entities.append(TuyaOutdoorBulbLight(controller, entry, idx))
    async_add_entities(entities)


class TuyaOutdoorMasterLight(LightEntity):
    """Whole-string master light entity with RGBCW + DP 51 scenes."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_color_modes = {ColorMode.HS, ColorMode.COLOR_TEMP}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, controller: TuyaOutdoorController, entry: ConfigEntry) -> None:
        self._ctrl = controller
        self._entry = entry
        self._attr_unique_id = f"{controller.device_id}_master"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, controller.device_id)},
            name="Smart Permanent Outdoor Lights",
            manufacturer="Tuya / BYR",
            model="BYR-OE-ST-60D-30M-36V",
        )
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._ctrl.add_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()

    @property
    def available(self) -> bool:
        return self._ctrl.available

    @property
    def is_on(self) -> bool:
        return bool(self._ctrl.dps.get(DP_SWITCH, False))

    @property
    def color_mode(self) -> ColorMode:
        if self._ctrl.dps.get(DP_WORK_MODE) == "white":
            return ColorMode.COLOR_TEMP
        return ColorMode.HS

    @property
    def brightness(self) -> int:
        if self._ctrl.dps.get(DP_WORK_MODE) == "white":
            raw = int(self._ctrl.dps.get(DP_BRIGHT, 1000))
            return max(1, min(255, round(raw * 255 / 1000)))
        hx = str(self._ctrl.dps.get(DP_COLOUR, "000003e803e8"))
        if len(hx) == 12:
            v = int(hx[8:12], 16)
            return max(1, min(255, round(v * 255 / 1000)))
        return 255

    @property
    def color_temp_kelvin(self) -> int:
        raw = int(self._ctrl.dps.get(DP_TEMP, 500))
        return round(MIN_KELVIN + (raw / 1000.0) * (MAX_KELVIN - MIN_KELVIN))

    @property
    def hs_color(self) -> tuple[float, float]:
        hx = str(self._ctrl.dps.get(DP_COLOUR, "000003e803e8"))
        if len(hx) == 12:
            h = int(hx[0:4], 16)
            s = int(hx[4:8], 16) / 10.0
            return (float(h), float(s))
        return (0.0, 0.0)

    @property
    def effect_list(self) -> list[str]:
        return [*SAVED_SLOTS.keys(), *SCENE_PRESETS.keys()]

    @property
    def effect(self) -> str | None:
        if self._ctrl.active_effect in SAVED_SLOTS:
            return self._ctrl.active_effect
        if self._ctrl.dps.get(DP_WORK_MODE) == "scene":
            return self._ctrl.active_effect
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        colors: list[str | None] = []
        is_on = self.is_on
        for i in range(1, self._ctrl.bulb_count + 1):
            if not is_on or i in self._ctrl.blocked_bulbs:
                colors.append(None)
                continue
            b = self._ctrl.bulbs.get(i)
            if not b or not b.get("on") or int(b.get("v", 0)) <= 0:
                colors.append(None)
            else:
                r, g, bl = colorsys.hsv_to_rgb(
                    (int(b.get("h", 0)) % 360) / 360.0,
                    max(0.0, min(1.0, int(b.get("s", 1000)) / 1000.0)),
                    max(0.0, min(1.0, int(b.get("v", 1000)) / 1000.0)),
                )
                colors.append(f"#{round(r*255):02x}{round(g*255):02x}{round(bl*255):02x}")
        return {
            "bulb_count": self._ctrl.bulb_count,
            "blocked_bulbs": sorted(self._ctrl.blocked_bulbs),
            "blocked_bulbs_spec": self._ctrl.blocked_bulbs_spec,
            "work_mode": self._ctrl.dps.get(DP_WORK_MODE),
            "bulb_colors": colors,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_EFFECT in kwargs:
            eff = kwargs[ATTR_EFFECT]
            if eff in SAVED_SLOTS:
                await self._ctrl.async_recall_saved_slot(SAVED_SLOTS[eff], eff)
                return
            if eff in SCENE_PRESETS:
                await self._ctrl.async_set_scene_b64(SCENE_PRESETS[eff], eff)
                return

        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            kelvin = kwargs[ATTR_COLOR_TEMP_KELVIN]
            temp_1000 = round(
                (kelvin - MIN_KELVIN) / (MAX_KELVIN - MIN_KELVIN) * 1000
            )
            br = kwargs.get(ATTR_BRIGHTNESS, self.brightness)
            bright_1000 = max(10, round(br * 1000 / 255))
            await self._ctrl.async_set_white(bright_1000, temp_1000)
            return

        if ATTR_HS_COLOR in kwargs or (
            ATTR_BRIGHTNESS in kwargs and self._ctrl.dps.get(DP_WORK_MODE) == "colour"
        ):
            h, s = kwargs.get(ATTR_HS_COLOR, self.hs_color)
            br = kwargs.get(ATTR_BRIGHTNESS, self.brightness)
            await self._ctrl.async_fill_colour(
                round(h), round(s * 10), max(10, round(br * 1000 / 255))
            )
            return

        if ATTR_BRIGHTNESS in kwargs:
            bright_1000 = max(10, round(kwargs[ATTR_BRIGHTNESS] * 1000 / 255))
            temp_1000 = int(self._ctrl.dps.get(DP_TEMP, 500))
            await self._ctrl.async_set_white(bright_1000, temp_1000)
            return

        await self._ctrl.async_set_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._ctrl.async_set_power(False)


class TuyaOutdoorBulbLight(LightEntity):
    """Individual addressable bulb entity backed by DP 61 paint_colour_data."""

    _attr_has_entity_name = True
    _attr_supported_color_modes = {ColorMode.HS}
    _attr_color_mode = ColorMode.HS

    def __init__(
        self, controller: TuyaOutdoorController, entry: ConfigEntry, bulb_index: int
    ) -> None:
        self._ctrl = controller
        self._entry = entry
        self._idx = bulb_index
        self._attr_name = f"Bulb {bulb_index:02d}"
        self._attr_unique_id = f"{controller.device_id}_bulb_{bulb_index:02d}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, controller.device_id)},
        )
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._ctrl.add_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()

    @property
    def available(self) -> bool:
        return self._ctrl.available

    @property
    def is_on(self) -> bool:
        if not self._ctrl.dps.get(DP_SWITCH, False):
            return False
        return bool(self._ctrl.bulbs.get(self._idx, {}).get("on", False))

    @property
    def brightness(self) -> int:
        v = int(self._ctrl.bulbs.get(self._idx, {}).get("v", 1000))
        return max(1, min(255, round(v * 255 / 1000)))

    @property
    def hs_color(self) -> tuple[float, float]:
        st = self._ctrl.bulbs.get(self._idx, {})
        return (float(st.get("h", 0)), float(st.get("s", 1000)) / 10.0)

    async def async_turn_on(self, **kwargs: Any) -> None:
        cur = self._ctrl.bulbs.get(self._idx, {"h": 0, "s": 1000, "v": 1000})
        if ATTR_HS_COLOR in kwargs:
            h = round(kwargs[ATTR_HS_COLOR][0])
            s = round(kwargs[ATTR_HS_COLOR][1] * 10)
        else:
            h = int(cur.get("h", 0))
            s = int(cur.get("s", 1000))
        if ATTR_BRIGHTNESS in kwargs:
            v = max(10, round(kwargs[ATTR_BRIGHTNESS] * 1000 / 255))
        else:
            v = max(10, int(cur.get("v", 1000)) or 1000)
        self._ctrl.queue_bulb_update(self._idx, True, h, s, v)

    async def async_turn_off(self, **kwargs: Any) -> None:
        cur = self._ctrl.bulbs.get(self._idx, {"h": 0, "s": 1000, "v": 0})
        self._ctrl.queue_bulb_update(
            self._idx, False, int(cur.get("h", 0)), int(cur.get("s", 1000)), 0
        )
