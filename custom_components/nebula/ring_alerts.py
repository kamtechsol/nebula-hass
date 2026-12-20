"""Ring alerts: when an alarm or timer goes off on the panel, push an alert to the
phones picked in Configure → Ring alerts, through Home Assistant's own Companion
app push (`notify.mobile_app_*`). A stand-in until Nebula has its own push sender.

* ringing starts → one alert per phone, tagged so it can be replaced / cleared,
  with Stop + Snooze (alarm) or Stop + "+1 min" (timer) buttons; tapping it opens
  Nebula Home (`nebulahome://ringing`).
* ringing stops (panel, voice, another phone) → `clear_notification` everywhere.
* a button press arrives as `mobile_app_notification_action` → forwarded to the
  panel as `dismiss` / `snooze` / `dismiss` + `timer_add 60`.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback

from .const import CONF_RING_TARGETS

_LOGGER = logging.getLogger(__name__)

TAG = "nebula_ring"
ACT_STOP = "NEBULA_STOP"
ACT_SNOOZE = "NEBULA_SNOOZE"
ACT_PLUS1 = "NEBULA_PLUS1"
DEEP_LINK = "nebulahome://ringing"


def phone_targets(hass: HomeAssistant) -> list[str]:
    """Companion-app notify services (one per phone) — the choices on the options page."""
    return sorted(s for s in hass.services.async_services().get("notify", {}) if s.startswith("mobile_app_"))


def ringing_item(media: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """("alarm" | "timer", item) for what is ringing now, alarms first."""
    if not media.get("ringing"):
        return None
    for a in media.get("alarms") or []:
        if a.get("fired"):
            return "alarm", a
    for t in media.get("timers") or []:
        if t.get("fired") and not t.get("sleep"):
            return "timer", t
    return "alarm", {}


def alert_payload(media: dict[str, Any]) -> dict[str, Any] | None:
    """The notify call's data for the current ring, or None if nothing rings."""
    hit = ringing_item(media)
    if hit is None:
        return None
    kind, item = hit
    where = media.get("name") or "Nebula"
    label = (item.get("label") or "").strip()
    if kind == "alarm":
        title = f"Alarm · {label}" if label else "Alarm"
        when = item.get("timeLabel") or ""
        message = f"{when} — ringing on {where}" if when else f"Ringing on {where}"
        second = {"action": ACT_SNOOZE, "title": "Snooze 9 min"}
    else:
        title = f"Timer done · {label}" if label else "Timer done"
        message = f"Time’s up on {where}"
        second = {"action": ACT_PLUS1, "title": "+1 min"}
    return {
        "title": title,
        "message": message,
        "data": {
            "tag": TAG,
            "group": "nebula",
            # Android Companion
            "channel": "alarm_stream",
            "importance": "high",
            "priority": "high",
            "ttl": 0,
            "sticky": True,
            "clickAction": DEEP_LINK,
            # iOS Companion
            "url": DEEP_LINK,
            "push": {"interruption-level": "time-sensitive"},
            "actions": [{"action": ACT_STOP, "title": "Stop"}, second],
        },
    }


async def _notify_all(hass: HomeAssistant, targets: list[str], data: dict[str, Any]) -> None:
    for svc in targets:
        svc = svc.removeprefix("notify.")
        if not hass.services.has_service("notify", svc):
            _LOGGER.debug("Ring alerts: %s is gone, skipping", svc)
            continue
        try:
            await hass.services.async_call("notify", svc, data, blocking=False)
        except Exception:  # noqa: BLE001 — one bad phone must not stop the rest
            _LOGGER.warning("Ring alerts: notify.%s failed", svc, exc_info=True)


@callback
def async_setup(hass: HomeAssistant, entry: ConfigEntry, panel) -> CALLBACK_TYPE:
    """Wire the panel channel and the Companion action event. Returns the unsubscriber."""
    last: dict[str, Any] = {"key": None}

    @callback
    def _on_panel(event: dict[str, Any]) -> None:
        if event.get("type") != "media":
            return
        media = event.get("media") or {}
        hit = ringing_item(media)
        key = None if hit is None else f"{hit[0]}:{hit[1].get('id')}"
        if key == last["key"]:
            return
        last["key"] = key
        targets = list(entry.options.get(CONF_RING_TARGETS) or [])
        if not targets:
            return
        if hit is None:
            hass.async_create_task(_notify_all(hass, targets, {"message": "clear_notification", "data": {"tag": TAG}}))
        else:
            payload = alert_payload(media)
            if payload:
                hass.async_create_task(_notify_all(hass, targets, payload))

    @callback
    def _on_action(event: Event) -> None:
        action = event.data.get("action")
        if action not in (ACT_STOP, ACT_SNOOZE, ACT_PLUS1):
            return
        hass.async_create_task(_run_action(action))

    async def _run_action(action: str) -> None:
        if action == ACT_SNOOZE:
            await panel.send_command("snooze")
            return
        hit = ringing_item(panel.media)
        await panel.send_command("dismiss")
        if action == ACT_PLUS1 and hit and hit[0] == "timer":
            await panel.send_command("timer_add", seconds=60, label=hit[1].get("label") or "")

    unsubs = [panel.add_listener(_on_panel), hass.bus.async_listen("mobile_app_notification_action", _on_action)]

    @callback
    def _unsub() -> None:
        for u in unsubs:
            u()

    return _unsub
