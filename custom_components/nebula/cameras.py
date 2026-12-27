"""Live cameras on the panel.

Which cameras: only those ticked in Configure → Cameras. The panel gets their names
and whether they're online, plus doorbell and motion alerts, over one subscription:

    {"id": 1, "type": "nebula/cameras"}
        -> {"type": "cameras", "cameras": [{"id", "name", "online", "doorbell", "brand", "battery"}]}   (now, and when it changes)
        -> {"type": "events", "events": [{"at", "id", "name", "kind"}]}   (newest first; now, and when it changes)
        -> {"type": "alert", "kind": "doorbell" | "motion" | "person" | "sound", "id", "name", "at", "late"}
           ("late": only heard about by asking Ring, up to a minute afterwards)
    {"id": 2, "type": "nebula/cameras/clear_events"}   (empties the list for every panel)

    GET /api/nebula/camera_snapshot/<entity_id> -> a JPEG, for battery cameras, which panels
    don't open live by themselves. `X-Nebula-Fresh: 0` means it is an older picture.

The event list keeps times only, never pictures, for KEEP_DAYS.
Every panel subscribes for itself, so an alert reaches all of them. The video never
passes through here: panels use Home Assistant's own `camera/webrtc/*` commands.
"""

from __future__ import annotations

import asyncio
from http import HTTPStatus
import logging
import re
import time
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CONF_CAMERAS, DOMAIN

_LOGGER = logging.getLogger(__name__)

SIGNAL = f"{DOMAIN}_cameras"
STREAM = 2  # CameraEntityFeature.STREAM
OFF = (STATE_UNAVAILABLE, STATE_UNKNOWN)
# An event entity gets its old time back after a restart; that isn't a new ring.
FRESH_S = 30
KEEP_DAYS = 7
KEEP = 200  # stored
SHOW = 50  # sent to a panel
# A camera watching a busy street reports motion again and again; one line a minute is enough.
QUIET_S = 60
# Motion Ring told us about later than this isn't worth interrupting anyone for.
LATE_S = 90
_FEED = f"{DOMAIN}_camera_events"
# Panels ask every 18 seconds; two panels asking at once wake the camera only once.
SNAP_AGE_S = 15
SNAP_WAIT_S = 10


def _device_id(hass: HomeAssistant, entity_id: str) -> str | None:
    entry = er.async_get(hass).async_get(entity_id)
    return entry.device_id if entry else None


def _name(hass: HomeAssistant, entity_id: str) -> str:
    """The device's name ("Front Door"), not the entity's ("Front Door Live view")."""
    device = dr.async_get(hass).async_get(_device_id(hass, entity_id) or "")
    state = hass.states.get(entity_id)
    return (device and (device.name_by_user or device.name)) or (state and state.name) or entity_id


def _brand(hass: HomeAssistant, entity_id: str) -> str:
    """The maker as Home Assistant knows it ("Ring", "Google Nest"), without "Inc." and the like."""
    device = dr.async_get(hass).async_get(_device_id(hass, entity_id) or "")
    return re.sub(r"[,\s]+(inc|ltd|llc|corp|gmbh|co)\.?$", "", (device and device.manufacturer) or "", flags=re.I).strip()


def _is_visitor(entry: er.RegistryEntry | None) -> bool:
    """Reolink reports a doorbell press as a "visitor" sensor instead of a doorbell event."""
    return bool(entry) and entry.domain == "binary_sensor" and entry.translation_key == "visitor"


def _has_doorbell(hass: HomeAssistant, entity_id: str) -> bool:
    device_id = _device_id(hass, entity_id)
    return bool(device_id) and any(
        (e.domain == "event" and (e.device_class or e.original_device_class) == "doorbell") or _is_visitor(e)
        for e in er.async_entries_for_device(er.async_get(hass), device_id)
    )


def _on_battery(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether the camera reports a battery level. Ring gives wired ones the sensor too, without a value."""
    device_id = _device_id(hass, entity_id)
    return bool(device_id) and any(
        e.domain == "sensor"
        and (e.device_class or e.original_device_class) == "battery"
        and (state := hass.states.get(e.entity_id))
        and state.state.replace(".", "", 1).isdigit()
        for e in er.async_entries_for_device(er.async_get(hass), device_id)
    )


def live_cameras(hass: HomeAssistant) -> dict[str, str]:
    """{entity_id: name} of every camera that has live video — the choices on the options page."""
    found = {
        s.entity_id: _name(hass, s.entity_id)
        for s in hass.states.async_all("camera")
        if s.attributes.get("supported_features", 0) & STREAM
    }
    return dict(sorted(found.items(), key=lambda kv: kv[1].lower()))


def chosen(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The cameras the owner ticked, as the panel sees them."""
    ids = {c for entry in hass.config_entries.async_entries(DOMAIN) for c in entry.options.get(CONF_CAMERAS) or []}
    out = [
        {
            "id": state.entity_id,
            "name": _name(hass, state.entity_id),
            "online": state.state != STATE_UNAVAILABLE,
            "doorbell": _has_doorbell(hass, state.entity_id),
            "brand": _brand(hass, state.entity_id),
            "battery": _on_battery(hass, state.entity_id),
        }
        for c in ids
        if (state := hass.states.get(c))
    ]
    return sorted(out, key=lambda c: c["name"].lower())


def _alert_kind(hass: HomeAssistant, event: Event) -> str | None:
    """"doorbell", "motion" or None for a state change."""
    new, old = event.data.get("new_state"), event.data.get("old_state")
    if new is None or new.state in OFF:
        return None
    kind = new.attributes.get("device_class")
    if new.domain == "event" and kind in ("doorbell", "motion"):
        at = dt_util.parse_datetime(new.state)
        if (old is None or old.state != new.state) and at and (dt_util.utcnow() - at).total_seconds() < FRESH_S:
            return kind
    if new.domain == "binary_sensor" and new.state == "on" and old and old.state == "off":
        if kind == "motion":
            return kind
        if _is_visitor(er.async_get(hass).async_get(new.entity_id)):
            return "doorbell"
    return None


def _polled(hass: HomeAssistant, event: Event) -> tuple[str, float] | None:
    """(kind, seconds) from Ring's "last activity" sensor, which Home Assistant asks for once a minute.

    It fills the list in when Ring's instant alerts don't arrive. Too late for a doorbell, fine for motion, and
    "on_demand" (somebody watching live, this panel included) isn't something the camera noticed.
    """
    new = event.data.get("new_state")
    entry = er.async_get(hass).async_get(event.data["entity_id"])
    if new is None or entry is None or entry.translation_key != "last_activity":
        return None
    kind = {"ding": "doorbell", "motion": "motion"}.get(str(new.attributes.get("category")))
    at = dt_util.parse_datetime(new.state)
    return (kind, at.timestamp()) if kind and at else None


def _detail(event: Event, kind: str) -> str:
    """Nest says what it saw: "camera_person", "camera_sound"."""
    said = str(event.data["new_state"].attributes.get("event_type") or "")
    return next((k for k in ("person", "sound") if kind == "motion" and k in said), kind)


class Feed:
    """What the cameras noticed, newest last: {"at": seconds, "id": entity_id, "kind"}."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[list[dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.camera_events", private=True)
        self._items: list[dict[str, Any]] = []

    async def load(self) -> None:
        self._items = (await self._store.async_load() or []) + self._items
        self.push()

    def add(self, entity_id: str, kind: str, at: float | None = None) -> None:
        """[at] is given for something heard about late: skipped if the list already has it."""
        now = at or time.time()
        if (kind != "doorbell" or at) and any(
            i["id"] == entity_id and (i["kind"] == kind or at) and abs(now - i["at"]) < QUIET_S for i in self._items
        ):
            return
        self._items.append({"at": now, "id": entity_id, "kind": kind})
        self._items.sort(key=lambda i: i["at"])
        self._save()

    def clear(self) -> None:
        self._items = []
        self._save()

    def _save(self) -> None:
        oldest = time.time() - KEEP_DAYS * 86400
        self._items = [i for i in self._items if i["at"] > oldest][-KEEP:]
        self._store.async_delay_save(lambda: self._items, 5)
        self.push()

    def message(self) -> dict[str, Any]:
        """Only cameras that are ticked now: unticking one hides its past too."""
        names = {c["id"]: c["name"] for c in chosen(self._hass)}
        oldest = time.time() - KEEP_DAYS * 86400
        shown = [{**i, "name": names[i["id"]]} for i in reversed(self._items) if i["id"] in names and i["at"] > oldest]
        return {"type": "events", "events": shown[:SHOW]}

    @callback
    def push(self) -> None:
        async_dispatcher_send(self._hass, SIGNAL, self.message())


@callback
def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> CALLBACK_TYPE:
    """Watch the chosen cameras. Returns the function that stops it."""
    last: list[dict[str, Any]] | None = None
    told: dict[str, float] = {}  # camera -> when its last motion alert was
    if (feed := hass.data.get(_FEED)) is None:
        feed = hass.data[_FEED] = Feed(hass)
        entry.async_create_task(hass, feed.load())

    @callback
    def push_list() -> None:
        nonlocal last
        now = chosen(hass)
        if now != last:
            last = now
            async_dispatcher_send(hass, SIGNAL, {"type": "cameras", "cameras": now})
            feed.push()

    @callback
    def alert(cam: dict[str, Any], kind: str, at: float, late: bool = False) -> None:
        """Vivint reports the same motion twice, and a busy street all day: one a minute per camera is enough."""
        if kind != "doorbell":
            if abs(at - told.get(cam["id"], 0)) < QUIET_S:
                return
            told[cam["id"]] = at
        async_dispatcher_send(
            hass, SIGNAL, {"type": "alert", "kind": kind, "id": cam["id"], "name": cam["name"], "at": at, "late": late}
        )

    @callback
    def on_state(event: Event) -> None:
        entity_id: str = event.data["entity_id"]
        if entity_id.startswith("camera."):
            push_list()
        elif entity_id.startswith(("event.", "binary_sensor.")) and (kind := _alert_kind(hass, event)):
            if device_id := _device_id(hass, entity_id):
                for cam in chosen(hass):
                    if _device_id(hass, cam["id"]) == device_id:
                        alert(cam, _detail(event, kind), time.time())
                        feed.add(cam["id"], _detail(event, kind))
        elif entity_id.startswith("sensor."):
            new = event.data.get("new_state")
            if new and new.attributes.get("device_class") == "battery":
                push_list()
            elif new and "category" in new.attributes and (seen := _polled(hass, event)):
                device_id = _device_id(hass, entity_id)
                for cam in chosen(hass):
                    if _device_id(hass, cam["id"]) == device_id:
                        feed.add(cam["id"], *seen)
                        if seen[0] == "motion" and time.time() - seen[1] < LATE_S:
                            alert(cam, *seen, late=True)

    async def on_options(_hass: HomeAssistant, _entry: ConfigEntry) -> None:
        push_list()

    push_list()
    unsubs = [hass.bus.async_listen(EVENT_STATE_CHANGED, on_state), entry.add_update_listener(on_options)]
    return lambda: [u() for u in unsubs] and None


@websocket_api.websocket_command({vol.Required("type"): "nebula/cameras"})
@callback
def ws_cameras(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Subscribe a panel to the chosen cameras and their alerts."""

    @callback
    def send(payload: dict[str, Any]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], payload))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL, send)
    connection.send_result(msg["id"])
    send({"type": "cameras", "cameras": chosen(hass)})
    if feed := hass.data.get(_FEED):
        send(feed.message())


@websocket_api.websocket_command({vol.Required("type"): "nebula/cameras/clear_events"})
@callback
def ws_clear(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if feed := hass.data.get(_FEED):
        feed.clear()
    connection.send_result(msg["id"])


async def _fresh_picture(hass: HomeAssistant, entity_id: str) -> bytes | None:
    """A picture taken now, or None if this camera can't.

    Home Assistant's own picture of a Ring camera is a frame of its last recording, however old,
    so this asks the Ring library already running there. Not a public interface: any surprise
    means the older picture instead.
    """
    try:
        entry = er.async_get(hass).async_get(entity_id)
        source = hass.config_entries.async_get_entry(entry.config_entry_id)
        device = next(d for d in source.runtime_data.devices.video_devices if entry.unique_id.split("-")[0] == str(d.id))
        async with asyncio.timeout(SNAP_WAIT_S + 3):
            return await device.async_take_snapshot(max_age=SNAP_AGE_S, max_wait=SNAP_WAIT_S) or None
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("no fresh picture: %s", type(err).__name__)
        return None


class CameraSnapshotView(HomeAssistantView):
    """A recent picture of a ticked camera, without opening its live view."""

    url = "/api/nebula/camera_snapshot/{entity_id}"
    name = "api:nebula:camera_snapshot"
    requires_auth = True

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, tuple[float, bytes]] = {}

    async def get(self, request: web.Request, entity_id: str) -> web.Response:
        hass = request.app["hass"]
        if entity_id not in {c["id"] for c in chosen(hass) if c["online"]}:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        async with self._locks.setdefault(entity_id, asyncio.Lock()):
            taken, picture = self._last.get(entity_id, (0.0, b""))
            if time.monotonic() - taken < SNAP_AGE_S:
                return self._jpeg(picture, True)
            if picture := await _fresh_picture(hass, entity_id):
                self._last[entity_id] = (time.monotonic(), picture)
                return self._jpeg(picture, True)
        # Not at the top: a home without cameras may lack what this part of Home Assistant needs.
        from homeassistant.components.camera import async_get_image

        try:
            picture = (await async_get_image(hass, entity_id)).content
            # Other brands' pictures are taken now; Ring's is a frame of its last recording.
            entry = er.async_get(hass).async_get(entity_id)
            return self._jpeg(picture, not entry or entry.platform != "ring")
        except Exception:  # noqa: BLE001
            return web.Response(status=HTTPStatus.BAD_GATEWAY)

    @staticmethod
    def _jpeg(picture: bytes, fresh: bool) -> web.Response:
        return web.Response(
            body=picture,
            content_type="image/jpeg",
            headers={"X-Nebula-Fresh": "1" if fresh else "0", "Cache-Control": "no-store"},
        )


@callback
def async_register(hass: HomeAssistant) -> None:
    hass.http.register_view(CameraSnapshotView())
    websocket_api.async_register_command(hass, ws_cameras)
    websocket_api.async_register_command(hass, ws_clear)
