""""New pairing code" button on the Nebula device page — the easy way to get a
code for the Nebula app (or a panel) without Developer Tools. Pressing it runs
`nebula.pair_code`, which raises the "Pair the Nebula app" notification with a
fresh QR and 6-digit code."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .device import panel_device_info


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([NebulaPairCodeButton(entry)])


class NebulaPairCodeButton(ButtonEntity):
    _attr_icon = "mdi:qrcode-plus"
    _attr_name = "New pairing code"

    def __init__(self, entry: ConfigEntry) -> None:
        self._attr_unique_id = f"{entry.entry_id}_pair_code"
        self._attr_device_info = panel_device_info()

    async def async_press(self) -> None:
        await self.hass.services.async_call(
            DOMAIN, "pair_code", {}, blocking=True, context=self._context
        )
