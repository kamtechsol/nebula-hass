"""Shared helpers for the Nebula QR pairing flow.

The QR encodes a `nebula://pair?...` deep link the native app already
understands:

    nebula://pair?host=<lan-ip>&port=<port>&code=<single-use code>&name=<location>

The app scans it, POSTs the code to `/api/nebula/pair`, and gets a long-lived
token back — so the code (not a token) is what sits on screen.

When a Nebula web app URL is available, the QR instead encodes a plain
`http(s)://<webapp>/pair?...` link carrying the same query params — any
phone camera opens that straight into a browser (a custom scheme like
`nebula://` only does anything if the native app is already installed and
registered for it), landing on the web app's own `/pair` route, which does
the exact same code-for-token POST the native app does. The native app's QR
scanner is updated to recognize this URL shape too, so either form still
pairs it.

That URL comes from `CONF_WEBAPP_URL` (see const.py) if explicitly set, else
api.py falls back to the connected panel's own bundled copy — every panel's
embedded server (ControlServer.kt, :8770) now serves the web app under
`/app`, and the panel's source IP is already known from its own outbound
connection to us, so this needs zero configuration in the common case.
"""

from __future__ import annotations

import io
import socket
from urllib.parse import urlencode

from homeassistant.core import HomeAssistant


async def async_get_source_ip(hass: HomeAssistant) -> str | None:
    """This host's LAN IP, as seen from the default route."""
    try:
        from homeassistant.components.network import async_get_source_ip as _get

        return await _get(hass)
    except Exception:  # noqa: BLE001
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return None


async def async_lan_host_port(hass: HomeAssistant) -> tuple[str, int]:
    """Best-guess LAN address for the app to reach this Home Assistant."""
    port = hass.http.server_port or 8123
    host = await async_get_source_ip(hass) or "homeassistant.local"
    return host, port


def pair_uri(host: str, port: int, code: str, name: str, webapp_url: str = "") -> str:
    """Build the pairing link embedded in the QR.

    `webapp_url` (CONF_WEBAPP_URL, blank by default) switches the scheme from
    the native-app-only `nebula://pair?...` deep link to a plain `/pair?...`
    link on that web app, which any camera opens straight into a browser.
    """
    query = urlencode(
        {"host": host, "port": port, "code": code, "name": name or "Home Assistant"}
    )
    if webapp_url:
        return f"{webapp_url.rstrip('/')}/pair?{query}"
    return f"nebula://pair?{query}"


def qr_png(data: str, *, scale: int = 6, border: int = 4) -> bytes:
    """Render `data` to a PNG QR code. Requires `segno` (see manifest)."""
    import segno

    buff = io.BytesIO()
    segno.make(data, error="m").save(
        buff, kind="png", scale=scale, border=border, dark="#0b0b0f", light="#ffffff"
    )
    return buff.getvalue()
