"""The apps' "New code" button, with nothing to set up.

The apps post to a webhook before they have any access, asking for a fresh code. It only makes the pairing notification
appear for people signed in to Home Assistant; nothing is sent back. Home network only.

Homes set up before 1.20 did this with an automation on the same webhook. Home Assistant allows one handler per webhook, so
where such an automation is on, it stays in charge.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import logging
import time

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.start import async_at_started

_LOGGER = logging.getLogger(__name__)

WEBHOOK_ID = "nebula_pairing_request"
_AGAIN_AFTER = 30  # seconds: asking faster keeps the code, so nobody can keep changing it while it's being typed


@callback
def async_setup(
    hass: HomeAssistant, entry: ConfigEntry, domain: str, new_code: Callable[[bool], Awaitable[str | None]]
) -> None:
    """`new_code(fresh)` shows the pairing notification, with a new code if `fresh`."""
    ours = False
    last = -_AGAIN_AFTER

    async def _asked(_hass, _webhook_id, _request) -> None:
        nonlocal last
        fresh = time.monotonic() - last >= _AGAIN_AFTER
        if fresh:
            last = time.monotonic()
        await new_code(fresh)

    @callback
    def _sync(*_) -> None:
        nonlocal ours
        if ours:
            return
        try:
            webhook.async_register(
                hass, domain, "Nebula pairing request", WEBHOOK_ID, _asked, local_only=True, allowed_methods=["POST"]
            )
        except ValueError:
            _LOGGER.debug("Nebula: an automation already answers pairing requests")
            return
        ours = True

    @callback
    def _stop() -> None:
        if ours:
            webhook.async_unregister(hass, WEBHOOK_ID)

    entry.async_on_unload(_stop)
    # Home Assistant switches automations on just before it's "started", so theirs goes first.
    entry.async_on_unload(async_at_started(hass, _sync))
    entry.async_on_unload(hass.bus.async_listen("automation_reloaded", _sync))
