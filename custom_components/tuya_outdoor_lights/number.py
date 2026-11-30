"""Number entity for DP 53 (lightpixel_number_set)."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .protocol import TuyaOutdoorController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    controller: TuyaOutdoorController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TuyaOutdoorPixelCountNumber(controller)])


class TuyaOutdoorPixelCountNumber(NumberEntity):
    """Number entity controlling DP 53 active pixel/bulb count."""

    _attr_has_entity_name = True
    _attr_name = "Active Bulb Count"
    _attr_native_min_value = 1
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:led-strip-variant"

    def __init__(self, controller: TuyaOutdoorController) -> None:
        self._ctrl = controller
        self._attr_unique_id = f"{controller.device_id}_pixel_count"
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
    def native_max_value(self) -> float:
        return float(self._ctrl.max_pixels)

    @property
    def native_value(self) -> float:
        return float(self._ctrl.bulb_count)

    async def async_set_native_value(self, value: float) -> None:
        await self._ctrl.async_set_pixel_count(int(value))
