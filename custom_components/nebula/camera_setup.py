"""Guided camera setup for the sidebar page (`nebula/camera_setup`).

Each brand is one entry in BRANDS: what it needs, the steps, and what to try when alerts don't
arrive. Everything else is read from Home Assistant, so a brand that isn't listed works too, with
general steps. Signing in happens in Home Assistant; no camera password ever passes through here.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
)
from homeassistant.const import STATE_UNAVAILABLE, __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import IntegrationNotFound, async_get_integration

from . import cameras
from .const import CONF_CAMERAS, CONF_NO_CAMERAS, DOMAIN

ADD = "/config/integrations/dashboard/add?domain="
PAGE = "/config/integrations/integration/"
OTHER = "other"


def _step(text: str, label: str = "", url: str = "") -> dict[str, str]:
    return {"text": text, "label": label, "url": url}


_ALERT_TIPS = [
    "Check that motion detection is on in the camera's own app.",
    "Try again closer to the camera. Many cameras ignore small or far away movement.",
]

BRANDS: dict[str, dict[str, Any]] = {
    "ring": {
        "name": "Ring", "star": True, "effort": "Easy. You need your Ring sign-in",
        "steps": [
            _step("Check that the camera works in the Ring app."),
            _step("Add Ring in Home Assistant. Sign in there and type the code Ring sends you.", "Add Ring", ADD + "ring"),
        ],
        "tips": [
            "In Ring's Control Center, open Authorized Client Devices and remove old entries that start with "
            "“ring-doorbell:HomeAssistant” or “Python”. Never remove your phones.",
            "In Home Assistant, open Ring's menu and choose Reconfigure.",
            "On ring.com, turn the camera's motion warning off, wait 30 seconds and turn it on again.",
        ],
    },
    "nest": {
        "name": "Google Nest", "star": True, "effort": "Takes a while. Google charges US$5 once",
        "note": "Google makes this a long one: several of its own pages and a US$5 fee you can't get back. It needs a personal "
                "Google account, not Workspace. Check that your camera is on the supported list before you pay.",
        "guide": "https://www.home-assistant.io/integrations/nest/",
        "steps": [
            _step("Check your camera and read the steps in Home Assistant's guide. Keep it open next to this page.",
                  "Open the guide", "https://www.home-assistant.io/integrations/nest/"),
            _step("In Google Cloud, create a project, turn on its two services and set the sign-in page to “In production”. "
                  "Left on “Testing”, Google signs you out every 7 days.", "Google Cloud", "https://console.cloud.google.com/"),
            _step("Pay the fee and create a Device Access project.", "Device Access", "https://console.nest.google.com/device-access"),
            _step("Create the event topic the guide describes. Without it you get video but no alerts."),
            _step("Add Google Nest in Home Assistant and paste your keys there.", "Add Google Nest", ADD + "nest"),
        ],
        "tips": [
            "Set Nest up before December 2026? Google planned to stop its old event topics on November 30, 2026. In Home Assistant, "
            "open Nest's menu, choose Reconfigure and create a new topic.",
            "In Device Access, check that events are turned on for your project.",
        ],
    },
    "vivint": {
        "name": "Vivint", "star": True, "effort": "Two parts: install an add-on, then sign in",
        "note": "Vivint works through an add-on made by a volunteer, not by Vivint or Home Assistant. It also brings your alarm, "
                "locks and garage doors into Home Assistant. Nebula leaves those alone. To use one with Nebula, turn it on in "
                "Home Assistant under Settings, Voice assistants, Expose.",
        "needs_ha": "2026.12", "guide": "https://github.com/natekspencer/ha-vivint",
        "steps": [
            _step("Check that you can still sign in to the Vivint app. Older Vivint systems that run on Alarm.com don't work."),
            _step("Install the Vivint add-on, then restart Home Assistant if it asks.", "Install Vivint",
                  "https://my.home-assistant.io/redirect/hacs_repository/?owner=natekspencer&repository=ha-vivint&category=integration"),
            _step("Add Vivint in Home Assistant. Sign in and type the code. Leave the disarm code empty: cameras don't need it.",
                  "Add Vivint", ADD + "vivint"),
        ],
        "tips": _ALERT_TIPS + ["A doorbell that stops after a few days is a known problem. Restarting Home Assistant brings it back."],
    },
    "reolink": {
        "name": "Reolink", "effort": "Easy, and stays in your home",
        "steps": [_step("Add Reolink in Home Assistant with the camera's own sign-in.", "Add Reolink", ADD + "reolink")],
        "tips": _ALERT_TIPS,
    },
    "unifiprotect": {
        "name": "UniFi Protect", "effort": "Easy, and stays in your home",
        "steps": [_step("Add UniFi Protect in Home Assistant with a local user from your UniFi console.", "Add UniFi Protect", ADD + "unifiprotect")],
        "tips": _ALERT_TIPS,
    },
    OTHER: {
        "name": "Another brand", "effort": "If Home Assistant can show it live, panels can too",
        "note": "Blink, August and Yale only give Home Assistant pictures or alerts, not live video. Arlo, Wyze, Eufy and SimpliSafe "
                "cameras have no built-in support in Home Assistant.",
        "steps": [_step("Find your camera's brand in Home Assistant and follow its steps. No brand of its own? Try ONVIF or Generic Camera.",
                        "Find my brand", "/config/integrations/dashboard/add")],
        "tips": _ALERT_TIPS,
    },
}  # fmt: skip


def _state(hass: HomeAssistant, domain: str) -> str:
    """How far a brand is: none, found (seen on the network), starting, signin, failed or connected."""
    flows = {f["context"].get("source") for f in hass.config_entries.flow.async_progress_by_handler(domain)}
    entries = hass.config_entries.async_entries(domain, include_ignore=False, include_disabled=False)
    if not entries:
        return "found" if flows - {SOURCE_USER, SOURCE_IMPORT, SOURCE_REAUTH, SOURCE_RECONFIGURE} else "none"
    if SOURCE_REAUTH in flows:
        return "signin"
    states = {e.state for e in entries}
    if ConfigEntryState.LOADED in states:
        return "connected"
    if states & {ConfigEntryState.NOT_LOADED, ConfigEntryState.SETUP_IN_PROGRESS}:
        return "starting"
    return "failed"


def _too_old(needs: str) -> bool:
    return tuple(map(int, HA_VERSION.split(".")[:2])) < tuple(map(int, needs.split(".")))


async def _brand(hass: HomeAssistant, domain: str, found: dict[str, str]) -> dict[str, Any]:
    info = BRANDS[domain]
    out = {"id": domain, "state": "none", "star": False, "note": "", "guide": "", "video": 0, "problem": ""} | info
    if domain == OTHER:
        out["video"] = sum(d not in BRANDS for d in found.values())
        out["state"] = "connected" if out["video"] else "none"
        return out
    out["state"], out["video"], out["page"] = _state(hass, domain), sum(d == domain for d in found.values()), PAGE + domain
    if out["state"] == "found":
        # Home Assistant already has its form open for this one.
        out["steps"] = [s | {"url": "/config/integrations/dashboard"} if s["url"] == ADD + domain else s for s in info["steps"]]
    if out["state"] == "none" and (needs := info.get("needs_ha")):
        if _too_old(needs):
            out["problem"] = f"{info['name']} needs Home Assistant {needs} or newer. You have {HA_VERSION}, so update that first."
        else:
            try:
                await async_get_integration(hass, domain)
                out["installed"] = True
            except IntegrationNotFound:
                out["installed"] = False
    return out


def _platforms(hass: HomeAssistant, ids) -> dict[str, str]:
    """{entity_id: integration it comes from}"""
    registry = er.async_get(hass)
    return {i: (e.platform if (e := registry.async_get(i)) else "") for i in ids}


async def status(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    live = cameras.live_cameras(hass)
    platforms = _platforms(hass, live)
    chosen = entry.options.get(CONF_CAMERAS) or []
    return {
        "brands": [await _brand(hass, d, platforms) for d in BRANDS],
        "none": bool(entry.options.get(CONF_NO_CAMERAS)) and not chosen,
        "cameras": [
            {
                "id": i, "name": name, "chosen": i in chosen,
                "brand": platforms[i] if platforms[i] in BRANDS else OTHER,
                "maker": cameras._brand(hass, i),
                "online": hass.states.get(i).state != STATE_UNAVAILABLE,
                "doorbell": cameras._has_doorbell(hass, i), "battery": cameras._on_battery(hass, i),
            }
            for i, name in live.items()
        ],
    }  # fmt: skip


def step(hass: HomeAssistant, entry: ConfigEntry | None) -> dict[str, Any]:
    """The optional Cameras line in the setup checklist."""
    item = dict(id="cameras", required=False, title="Cameras", action="page")
    options = entry.options if entry else {}
    chosen = options.get(CONF_CAMERAS) or []
    broken = next((b["name"] for d, b in BRANDS.items() if d != OTHER and _state(hass, d) == "signin"), None)
    if chosen and broken:
        return item | dict(state="attention", detail=f"{broken} needs you to sign in again")
    if chosen:
        return item | dict(state="ok", detail=f"{len(chosen)} camera{'s' * (len(chosen) != 1)} on your panels")
    if options.get(CONF_NO_CAMERAS):
        return item | dict(state="ok", detail="You're not using cameras")
    if n := len(cameras.live_cameras(hass)):
        return item | dict(state="todo", detail=f"{n} found. Choose which ones panels may show")
    return item | dict(state="todo", detail="See who's at the door. Works with Ring, Google Nest, Vivint and more")


@websocket_api.websocket_command(
    {
        vol.Required("type"): "nebula/camera_setup",
        vol.Optional("cameras"): [vol.All(str, vol.Match(r"^camera\."))],
        vol.Optional("none"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_camera_setup(hass, connection, msg) -> None:
    """How far each brand is and which cameras there are; `cameras` / `none` save a choice first."""
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    if entry is None:
        connection.send_error(msg["id"], "not_ready", "Nebula not set up")
        return
    if "cameras" in msg or "none" in msg:
        live = cameras.live_cameras(hass)
        # A chosen camera that is missing right now stays chosen.
        gone = [c for c in entry.options.get(CONF_CAMERAS) or [] if c not in live]
        picked = [] if msg.get("none") else gone + [c for c in msg.get("cameras", []) if c in live]
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_CAMERAS: picked, CONF_NO_CAMERAS: bool(msg.get("none"))}
        )
    connection.send_result(msg["id"], await status(hass, entry))


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_camera_setup)
