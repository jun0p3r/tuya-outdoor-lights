"""Text entity for persistent Blocked Bulbs mask (e.g. '14-28' or '12-18,30-35')."""
from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .protocol import TuyaOutdoorController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    controller: TuyaOutdoorController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TuyaOutdoorBlockedBulbsText(controller)])


class TuyaOutdoorBlockedBulbsText(RestoreEntity, TextEntity):
    """Editable mask of blocked/obscured bulb indices to keep turned off."""

    _attr_has_entity_name = True
    _attr_name = "Blocked Bulbs"
    _attr_icon = "mdi:lightbulb-off-outline"
    _attr_mode = TextMode.TEXT
    _attr_native_max = 255

    def __init__(self, controller: TuyaOutdoorController) -> None:
        self._ctrl = controller
        self._attr_unique_id = f"{controller.device_id}_blocked_bulbs"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, controller.device_id)},
        )
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state not in (None, "", "unknown", "unavailable"):
            self._ctrl.set_blocked_bulbs_local(last.state)
        self._unsub = self._ctrl.add_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()

    @property
    def native_value(self) -> str:
        return self._ctrl.blocked_bulbs_spec

    async def async_set_value(self, value: str) -> None:
        await self._ctrl.async_set_blocked_bulbs(value)
