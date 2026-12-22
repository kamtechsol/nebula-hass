"""Ring alerts: when an alarm or timer goes off on the panel, push an alert to the
phones picked in Configure → Ring alerts, through Home Assistant's own Companion
app push (`notify.mobile_app_*`). A stand-in until Nebula has its own push sender.

* ringing starts → an alert on each phone with Stop + Snooze (alarm) or Stop +
  "+1 min" (timer) buttons; tapping it opens Nebula Home (`nebulahome://ringing`).
* still ringing → sent again every REPEAT_S, SENDS times in all. Each has its own
  tag: iOS doesn't replace critical alerts and only clears the newest per tag.
* ringing stops (panel, voice, another phone) → `clear_notification` everywhere.
* a button press arrives as `mobile_app_notification_action` → forwarded to the
  panel as `dismiss` / `snooze` / `dismiss` + `timer_add 60`.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import slugify

from .const import CONF_RING_CRITICAL, CONF_RING_TARGETS

_LOGGER = logging.getLogger(__name__)

TAG = "nebula_ring"
ACT_STOP = "NEBULA_STOP"
ACT_SNOOZE = "NEBULA_SNOOZE"
ACT_PLUS1 = "NEBULA_PLUS1"
DEEP_LINK = "nebulahome://ringing"
REPEAT_S = 30
SENDS = 3


def phone_targets(hass: HomeAssistant) -> list[str]:
    """Companion-app notify services (one per phone) — the choices on the options page."""
    return sorted(s for s in hass.services.async_services().get("notify", {}) if s.startswith("mobile_app_"))


async def phones(hass: HomeAssistant) -> list[dict[str, str]]:
    """The same phones with names a person knows: {id, name, owner, model}. Nebula
    displays that run the Companion app are left out; they do the ringing."""
    entries = {slugify(f"mobile_app_{e.data.get('device_name')}"): e.data
               for e in hass.config_entries.async_entries("mobile_app")}
    out = []
    for svc in phone_targets(hass):
        d = entries.get(svc, {})
        if (d.get("manufacturer") or "").lower() in ("amazon", "amzn"):
            continue
        user = await hass.auth.async_get_user(d["user_id"]) if d.get("user_id") else None
        out.append({
            "id": svc,
            "name": d.get("device_name") or svc.removeprefix("mobile_app_").replace("_", " "),
            "owner": (user.name if user else None) or "",
            "model": d.get("model") or "",
        })
    return out


def settings(entry: ConfigEntry) -> tuple[list[str], bool]:
    """(phones that get alerts, ring through silent mode)."""
    return list(entry.options.get(CONF_RING_TARGETS) or []), entry.options.get(CONF_RING_CRITICAL, True)


def _push(critical: bool) -> dict[str, Any]:
    if critical:
        return {"interruption-level": "critical", "sound": {"name": "default", "critical": 1, "volume": 1.0}}
    return {"interruption-level": "time-sensitive"}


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


def alert_payload(media: dict[str, Any], critical: bool = True, nth: int = 0) -> dict[str, Any] | None:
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
            "tag": f"{TAG}_{nth}",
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
            "push": _push(critical),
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


async def async_send_test(hass: HomeAssistant, entry: ConfigEntry, targets: list[str]) -> None:
    await _notify_all(hass, targets, {
        "title": "Nebula test alert",
        "message": "Alarms and timers will look and sound like this.",
        "data": {"tag": f"{TAG}_test", "group": "nebula", "channel": "alarm_stream", "importance": "high",
                 "priority": "high", "ttl": 0, "push": _push(settings(entry)[1])},
    })


@callback
def async_setup(hass: HomeAssistant, entry: ConfigEntry, panel) -> CALLBACK_TYPE:
    """Wire the panel channel and the Companion action event. Returns the unsubscriber."""
    last: dict[str, Any] = {"key": None, "sent_to": [], "again": None}

    @callback
    def _stop_repeat() -> None:
        if last["again"]:
            last["again"]()
            last["again"] = None

    @callback
    def _send(nth: int) -> None:
        targets, critical = settings(entry)
        payload = alert_payload(panel.media, critical, nth)
        if not targets or not payload:
            return
        last["sent_to"] = sorted({*last["sent_to"], *targets})
        hass.async_create_task(_notify_all(hass, targets, payload))
        if nth + 1 < SENDS:
            @callback
            def _again(_now) -> None:
                last["again"] = None
                _send(nth + 1)

            last["again"] = async_call_later(hass, REPEAT_S, _again)

    async def _clear(targets: list[str]) -> None:
        for n in range(SENDS):
            await _notify_all(hass, targets, {"message": "clear_notification", "data": {"tag": f"{TAG}_{n}"}})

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
        _stop_repeat()
        if hit is not None:
            _send(0)
        elif last["sent_to"]:
            hass.async_create_task(_clear(last["sent_to"]))
            last["sent_to"] = []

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
        _stop_repeat()
        for u in unsubs:
            u()

    return _unsub
