"""The `/api/nebula/panel` channel.

The Nebula panel dials *out* to Home Assistant and holds one WebSocket open. It
streams its media snapshot up (same shape as the panel's `ControlState`), and
the integration sends media commands down. Nothing connects *to* the panel.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections.abc import Callable
from typing import Any

from aiohttp import WSMsgType, web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback

from .assist_build import ASSIST_BUILD

_LOGGER = logging.getLogger(__name__)

# How long the panel gets to answer a forwarded voice command.
_REPLY_TIMEOUT = 4


def empty_media() -> dict[str, Any]:
    return {
        "name": "Nebula",
        "source": "spotify",
        "selectedSource": "auto",
        "playing": False,
        "connected": False,
        "volume": 0,
        "shuffle": False,
        "track": {},
        "queue": [],
        "radio": {},
        "bluetooth": {},
        "eq": {},
        "timers": [],
        "alarms": [],
        "voiceListening": False,
        "wakeWord": "Hey Nebula",
        "ringing": False,
    }


class PanelChannel:
    """Holds the single panel WebSocket + the latest media snapshot."""

    def __init__(self, token: str) -> None:
        self._token = token
        self._device_id: str | None = None
        self._ws: web.WebSocketResponse | None = None
        self._media: dict[str, Any] = empty_media()
        self._last_seen = 0.0
        self._listeners: set[Callable[[dict[str, Any]], None]] = set()
        # The panel dials *out* to us, so its source IP is the one address we
        # never have to ask the user to type in — lets the pairing QR default
        # straight to the panel's own bundled web app (ControlServer.kt, :8770)
        # with zero config. Kept across reconnects; cleared only if a panel
        # genuinely never connects.
        self._panel_ip: str | None = None
        self._replies: dict[int, asyncio.Future[str | None]] = {}
        self._reply_id = 0

    def set_token(self, token: str) -> None:
        self._token = token

    def set_device_id(self, device_id: str | None) -> None:
        """The HA device-registry id of the "Nebula Panel" device. Sent to the
        panel on connect so it can scope its Assist pipeline runs to this device
        (needed for timers/alarms and room-aware media intents)."""
        self._device_id = device_id

    @property
    def device_id(self) -> str | None:
        return self._device_id

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    @property
    def media(self) -> dict[str, Any]:
        return self._media

    @property
    def panel_ip(self) -> str | None:
        return self._panel_ip

    @callback
    def add_listener(self, cb: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._listeners.add(cb)
        return lambda: self._listeners.discard(cb)

    @callback
    def _emit(self, event: dict[str, Any]) -> None:
        for cb in list(self._listeners):
            try:
                cb(event)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Nebula panel listener raised")

    async def send_command(self, action: str, **fields: Any) -> bool:
        """Forward a media command to the panel. False if the panel is offline."""
        return await self.send({"type": "command", "action": action, **fields})

    async def send(self, msg: dict[str, Any]) -> bool:
        """Send the panel a message. False if it is offline."""
        if not self.connected:
            return False
        await self._ws.send_json(msg)
        return True

    async def run_text(self, text: str) -> str | None:
        """Run a panel command said somewhere else (phone app, sidebar) on the
        panel. Returns the panel's answer, or None if it isn't one it knows.
        Raises TimeoutError when it never answers (panel app before 2.2.4),
        ConnectionError when it's offline or drops."""
        self._reply_id += 1
        rid = self._reply_id
        self._replies[rid] = fut = asyncio.get_running_loop().create_future()
        try:
            if not await self.send_command("voice_text", id=rid, text=text):
                raise ConnectionError("panel offline")
            async with asyncio.timeout(_REPLY_TIMEOUT):
                return await fut
        finally:
            self._replies.pop(rid, None)

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        if not await self._authorized(request):
            raise web.HTTPForbidden(text="unauthorized")

        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=0)
        await ws.prepare(request)

        if self._ws is not None and not self._ws.closed:
            await self._ws.close(code=4000, message=b"replaced")
        self._ws = ws
        self._panel_ip = request.remote
        _LOGGER.info("Nebula panel connected from %s", request.remote)
        self._emit({"type": "panel_status", "connected": True})

        # Hand the panel its HA identity so it can scope Assist pipeline runs.
        try:
            await ws.send_json(
                {"type": "welcome", "device_id": self._device_id, "assist_build": ASSIST_BUILD, "reports": True}
            )
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Nebula panel: welcome frame failed", exc_info=True)

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    self._on_message(msg.json())
                elif msg.type in (WSMsgType.CLOSED, WSMsgType.ERROR):
                    break
        finally:
            if self._ws is ws:
                self._ws = None
                self._media = empty_media()
                _LOGGER.info("Nebula panel disconnected")
                self._emit({"type": "panel_status", "connected": False})
                self._emit({"type": "media", "media": self._media})
        return ws

    async def _authorized(self, request: web.Request) -> bool:
        """Accept the panel token, or an *admin's* Home Assistant access token —
        so a panel that already has HA credentials (for voice) needs no extra
        setup. Deliberately NOT any authenticated user: this endpoint becomes
        "the panel" (every other client's commands + the device_id/welcome
        frame) for whoever opens it, so a non-admin household member's own
        token must not be enough to hijack it.
        """
        tok = request.query.get("token") or ""
        if not tok:
            auth = request.headers.get("Authorization", "")
            tok = auth[7:] if auth.startswith("Bearer ") else ""
        if tok and self._token and secrets.compare_digest(tok, self._token):
            return True
        hass = request.app["hass"]
        try:
            result = hass.auth.async_validate_access_token(tok)
            if hasattr(result, "__await__"):
                result = await result
        except Exception:  # noqa: BLE001
            result = None
        return bool(result and result.user and result.user.is_admin)

    def _on_message(self, msg: dict[str, Any]) -> None:
        self._last_seen = time.monotonic()
        if msg.get("type") in ("hello", "snapshot", "state"):
            payload = msg.get("state") or msg.get("payload") or dict(msg)
            payload.pop("type", None)
            self._media = {**empty_media(), **payload}
            self._emit({"type": "media", "media": self._media})
        elif msg.get("type") == "voice_reply":
            fut = self._replies.get(msg.get("id"))
            if fut is not None and not fut.done():
                reply = msg.get("reply")
                fut.set_result(reply if isinstance(reply, str) and reply else None)
        elif msg.get("type") == "report":
            self._emit({"type": "panel_report", "report": msg})  # reports.py
        else:
            # heartbeat / ack / anything else — signal liveness only
            self._emit({"type": "panel_ping"})


class NebulaPanelView(HomeAssistantView):
    """Unauthenticated (panel-token-gated) WebSocket endpoint for the panel."""

    url = "/api/nebula/panel"
    name = "api:nebula:panel"
    requires_auth = False

    def __init__(self, channel: PanelChannel) -> None:
        self._channel = channel

    async def get(self, request: web.Request) -> web.WebSocketResponse:
        return await self._channel.handle(request)
