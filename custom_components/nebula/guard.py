"""Connecting Vivint for its cameras also brings in the home's locks, garage doors and alarm.

Nebula leaves those alone until the owner turns them on under Settings > Voice assistants > Expose. That one switch covers
voice, the Nebula apps and the sidebar page. Home Assistant never exposes locks and alarms by itself, but it does expose
garage doors, so new Vivint ones are switched off as they arrive. Choices made before Nebula was there are left as they are.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity, async_should_expose
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

BRANDS = ("vivint",)
DOMAINS = ("lock", "cover", "alarm_control_panel")


def _ours(hass: HomeAssistant, entity_id: str) -> bool:
    if entity_id.partition(".")[0] not in DOMAINS:
        return False
    entry = er.async_get(hass).async_get(entity_id)
    return entry is not None and entry.platform in BRANDS


def off_limits(hass: HomeAssistant, entity_id: str) -> bool:
    return _ours(hass, entity_id) and not async_should_expose(hass, "conversation", entity_id)


def blocked(hass: HomeAssistant, *targets: dict[str, Any] | None) -> list[str]:
    """The devices in a command that Nebula must leave alone.

    ponytail: looks at named entities only, which is all the Nebula apps send. Add areas and devices if one ever does.
    """
    ids: list[str] = []
    for target in targets:
        named = (target or {}).get("entity_id") or []
        ids += named.split(",") if isinstance(named, str) else named
    ids = [i.strip().lower() for i in ids if isinstance(i, str)]
    if "all" in ids:
        ids = hass.states.async_entity_ids(DOMAINS)
    return [i for i in ids if off_limits(hass, i)]


@callback
def async_setup(hass: HomeAssistant) -> CALLBACK_TYPE:
    @callback
    def arrived(event: Event) -> None:
        if event.data["action"] == "create" and _ours(hass, event.data["entity_id"]):
            async_expose_entity(hass, "conversation", event.data["entity_id"], False)

    return hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, arrived)
