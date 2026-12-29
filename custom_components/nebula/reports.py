"""Crash reports, problem reports and ratings that people sent from their panel.

They stay in this Home Assistant: nothing here sends them on. The panel shows a
report word for word before it is sent, and keeps it until this side answers
"report_ok". Read, downloaded and deleted on the Nebula page (admins only):

    {"id": 1, "type": "nebula/reports"}
        -> {"reports": [{"id", "at", "got", "kind", ..., "picture": true}]}   (newest first)
    {"id": 2, "type": "nebula/reports/delete", "report": "<id>"}
    GET /api/nebula/report_picture/<id>
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
from http import HTTPStatus
import logging
from pathlib import Path
import time
from typing import Any, Final

from aiohttp import web
import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import STORAGE_DIR, Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

KINDS: Final = ("closed", "froze", "part", "bug", "rating")
# The same list as the panel's Reports.kt. Anything else is dropped here too.
TEXTS: Final = (
    "did", "area", "text", "stars", "doing", "steps", "error", "where",
    "app", "assist", "os", "model", "serial", "up", "memory", "free",
)  # fmt: skip
KEEP: Final = 50
MAX_TEXT: Final = 4_000
MAX_PICTURE: Final = 1_000_000
_DATA: Final = f"{DOMAIN}_reports"


def clean(msg: dict[str, Any]) -> tuple[dict[str, Any], bytes | None] | None:
    """What a panel sent -> (report, picture). None if it isn't a report."""
    at = msg.get("at")
    if msg.get("kind") not in KINDS or type(at) is not int or not 0 < at < 10**14:
        return None
    report: dict[str, Any] = {"at": at, "kind": msg["kind"]}
    for key in TEXTS:
        if isinstance(value := msg.get(key), str) and (
            value := "".join(c for c in value if c == "\n" or c.isprintable())[:MAX_TEXT].strip()
        ):
            report[key] = value
    # Sent again because the answer got lost? Then it's the same report.
    report["id"] = hashlib.sha256(f"{at} {report.get('serial', '')}".encode()).hexdigest()[:16]
    return report, _picture(msg.get("picture"))


def _picture(data: Any) -> bytes | None:
    if not isinstance(data, str) or len(data) > MAX_PICTURE * 4 // 3 + 4:
        return None
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if raw.startswith(b"\xff\xd8\xff") else None


class ReportStore:
    """The newest reports, and the pictures people added to them."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[list[dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.reports", private=True)
        self._dir = Path(hass.config.path(STORAGE_DIR, f"{DOMAIN}_report_pictures"))
        self._lock = asyncio.Lock()
        self._list: list[dict[str, Any]] | None = None

    async def all(self) -> list[dict[str, Any]]:
        async with self._lock:
            return list(await self._load())

    async def _load(self) -> list[dict[str, Any]]:
        if self._list is None:
            self._list = await self._store.async_load() or []
        return self._list

    async def add(self, report: dict[str, Any], picture: bytes | None) -> None:
        async with self._lock:
            old = await self._load()
            if any(r["id"] == report["id"] for r in old):
                return
            if picture:
                await self._hass.async_add_executor_job(self._write, report["id"], picture)
            new = sorted(
                [{**report, "got": int(time.time() * 1000), "picture": bool(picture)}, *old],
                key=lambda r: r["at"],
                reverse=True,
            )
            await self._keep(new[:KEEP], new[KEEP:])

    async def delete(self, report_id: str) -> None:
        async with self._lock:
            old = await self._load()
            await self._keep(
                [r for r in old if r["id"] != report_id], [r for r in old if r["id"] == report_id]
            )

    async def _keep(self, keep: list[dict[str, Any]], drop: list[dict[str, Any]]) -> None:
        self._list = keep
        await self._store.async_save(keep)
        for r in drop:
            if r["picture"]:
                await self._hass.async_add_executor_job(self._path(r["id"]).unlink, True)

    async def picture(self, report_id: str) -> bytes | None:
        # Only an id from the list ever becomes a file name.
        if not any(r["id"] == report_id and r["picture"] for r in await self.all()):
            return None
        try:
            return await self._hass.async_add_executor_job(self._path(report_id).read_bytes)
        except OSError:
            return None

    def _path(self, report_id: str) -> Path:
        return self._dir / f"{report_id}.jpg"

    def _write(self, report_id: str, picture: bytes) -> None:
        self._dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self._path(report_id)
        path.touch(mode=0o600)
        path.write_bytes(picture)


@websocket_api.websocket_command({vol.Required("type"): "nebula/reports"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_reports(hass, connection, msg) -> None:
    connection.send_result(msg["id"], {"reports": await hass.data[_DATA].all()})


@websocket_api.websocket_command(
    {vol.Required("type"): "nebula/reports/delete", vol.Required("report"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass, connection, msg) -> None:
    await hass.data[_DATA].delete(msg["report"])
    connection.send_result(msg["id"], {"reports": await hass.data[_DATA].all()})


class ReportPictureView(HomeAssistantView):
    """The picture somebody added to a report."""

    url = "/api/nebula/report_picture/{report_id}"
    name = "api:nebula:report_picture"
    requires_auth = True

    async def get(self, request: web.Request, report_id: str) -> web.Response:
        if not request["hass_user"].is_admin:
            return web.Response(status=HTTPStatus.FORBIDDEN)
        if (picture := await request.app["hass"].data[_DATA].picture(report_id)) is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.Response(
            body=picture,
            content_type="image/jpeg",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


@callback
def async_register(hass: HomeAssistant, panel) -> None:
    """Process-wide, once: the panel channel outlives a reload of the integration."""
    store = hass.data[_DATA] = ReportStore(hass)
    hass.http.register_view(ReportPictureView())
    websocket_api.async_register_command(hass, ws_reports)
    websocket_api.async_register_command(hass, ws_delete)

    async def _take(msg: dict[str, Any]) -> None:
        if (cleaned := clean(msg)) is None:
            _LOGGER.warning("A panel sent something that isn't a report")
            return
        await store.add(*cleaned)
        await panel.send({"type": "report_ok", "at": cleaned[0]["at"]})

    @callback
    def _on_panel(event: dict[str, Any]) -> None:
        if event.get("type") == "panel_report":
            hass.async_create_task(_take(event["report"]), "nebula report")

    panel.add_listener(_on_panel)
