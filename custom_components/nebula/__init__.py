"""The Nebula integration.

Gives the Nebula app + panel one place to talk to: a combined snapshot and
delta stream over Home Assistant's authenticated WebSocket API, a small REST
surface, LAN discovery via zeroconf, and connection-state sensors.
"""

from __future__ import annotations

import logging
import secrets
import socket
import time
from datetime import timedelta
from pathlib import Path

import voluptuous as vol

from homeassistant.components import panel_custom, persistent_notification, zeroconf
from homeassistant.components.http.auth import async_sign_path
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.loader import async_get_integration
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
    network,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .api import async_register_http
from .const import (
    CONF_CAMERAS, CONF_NO_CAMERAS,
    CONF_PANEL_TOKEN,
    CONF_RING_CRITICAL,
    CONF_RING_TARGETS,
    DATA_MANAGER,
    DATA_PANEL,
    DOMAIN,
    NOTIFY_PAIRING,
    PAIR_CODE_TTL,
    PAIR_TOKEN_PREFIX,
    SIGNAL_CLIENTS_CHANGED,
    ZEROCONF_TYPE,
)
from .device import PANEL_DEVICE
from . import game_intent
from . import help_intent
from . import knowledge_intent
from .manager import NebulaManager
from .pairing import async_get_source_ip, async_lan_host_port, pair_uri
from .panel import NebulaPanelView, PanelChannel
from . import spotify_link
from . import ring_alerts
from . import camera_setup, cameras, guard
from . import pair_request
from . import reports
from .websocket_api import async_register_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.MEDIA_PLAYER,
    Platform.CONVERSATION,
    Platform.TODO,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Nebula from a config entry."""
    domain_data = hass.data.setdefault(DOMAIN, {})

    # Panel <-> integration shared secret. Auto-generate + persist once.
    panel_token = entry.options.get(CONF_PANEL_TOKEN)
    if not panel_token:
        panel_token = secrets.token_hex(16)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_PANEL_TOKEN: panel_token}
        )
    # Never the full secret at INFO — HA bundles home-assistant.log into
    # diagnostics/support exports, which would leak it wholesale.
    _LOGGER.info("Nebula panel token: %s… (%d chars)", panel_token[:4], len(panel_token))

    # One process-wide panel channel.
    panel: PanelChannel = domain_data.get(DATA_PANEL) or PanelChannel(panel_token)
    panel.set_token(panel_token)
    domain_data[DATA_PANEL] = panel

    manager = NebulaManager(hass, entry.entry_id)
    manager.async_set_panel(panel)
    manager.async_start()
    domain_data[entry.entry_id] = {DATA_MANAGER: manager}

    # Spotify account link broker (per-entry state; HTTP surface registered once).
    await spotify_link.async_setup(hass, entry)

    # HTTP + WS command surfaces are process-wide; register once.
    if not domain_data.get("_http_registered"):
        async_register_http(hass)
        async_register_websocket(hass)
        cameras.async_register(hass)
        camera_setup.async_register(hass)
        spotify_link.async_register_http(hass)
        _async_register_services(hass)
        game_intent.async_register(hass)
        help_intent.async_register(hass)
        knowledge_intent.async_register(hass)
        reports.async_register(hass, panel)
        hass.http.register_view(NebulaPanelView(panel))
        await _async_register_sidebar_panel(hass)
        domain_data["_http_registered"] = True

    await _async_advertise(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register the "Nebula Panel" device and hand its id to the panel channel.
    # The panel sends this device_id on every Assist pipeline run so HA's built-in
    # intents (timers/alarms, room-aware media) have a device to resolve against.
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, **PANEL_DEVICE)
    panel.set_device_id(device.id)
    entry.async_on_unload(ring_alerts.async_setup(hass, entry, panel))
    entry.async_on_unload(cameras.async_setup(hass, entry))
    entry.async_on_unload(guard.async_setup(hass))
    _bind_voice(hass, entry, panel, device.id)

    hass.data[DOMAIN][entry.entry_id]["reload_key"] = _reload_key(entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))

    # Nebula OTA delivers updates to the panel / Cosmos UI devices — not a
    # manifest `dependencies` entry (that only gates on the *component module*
    # loading, and nebula_ota has no top-level async_setup, so it would be a
    # silent no-op whether or not the user has actually added it). A Repairs
    # issue is the real "red flag": visible in Settings, clears itself once
    # Nebula OTA is configured, and never blocks Nebula Smart Home itself from
    # loading just because updates aren't set up yet.
    _async_check_ota_companion(hass)

    # Show the pairing QR on first run (until an app has actually paired), and
    # take it down again as soon as one connects.
    await _async_setup_pairing_notification(hass, entry)
    pair_request.async_setup(
        hass, entry, DOMAIN, lambda fresh: _async_raise_pairing_notification(hass, regenerate=fresh)
    )

    async def _stop(_event) -> None:
        manager.async_stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop)
    )
    return True


ISSUE_MISSING_OTA = "missing_nebula_ota"


@callback
def _async_check_ota_companion(hass: HomeAssistant) -> None:
    """Red-flag (HA Repairs) if the Nebula OTA companion integration isn't
    configured — devices can't check for or receive updates without it."""
    configured = bool(hass.config_entries.async_entries("nebula_ota"))
    if configured:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_MISSING_OTA)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_MISSING_OTA,
        is_fixable=False,
        severity=ir.IssueSeverity.ERROR,
        translation_key=ISSUE_MISSING_OTA,
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    data = hass.data[DOMAIN].pop(entry.entry_id, None)
    if data:
        data[DATA_MANAGER].async_stop()

    aiozc = await zeroconf.async_get_async_instance(hass)
    info = hass.data[DOMAIN].pop("_zc_info", None)
    if info is not None:
        await aiozc.async_unregister_service(info)

    return unload_ok


@callback
def _reload_key(entry: ConfigEntry) -> tuple:
    """Everything that needs a reload when it changes. Ring alert and camera settings are
    read live, so changing them must not drop the panel and the apps."""
    return dict(entry.data), {k: v for k, v in entry.options.items() if k not in (CONF_RING_TARGETS, CONF_RING_CRITICAL, CONF_CAMERAS, CONF_NO_CAMERAS)}


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    data = hass.data.get(DOMAIN, {}).get(entry.entry_id) or {}
    if data.get("reload_key") == _reload_key(entry):
        return
    await hass.config_entries.async_reload(entry.entry_id)


# --------------------------------------------------------------------------- #
#  QR pairing notification                                                     #
# --------------------------------------------------------------------------- #


def _manager_for(hass: HomeAssistant):
    for data in hass.data.get(DOMAIN, {}).values():
        if isinstance(data, dict) and DATA_MANAGER in data:
            return data[DATA_MANAGER]
    return None


async def _async_pairing_owner(hass: HomeAssistant):
    """The human user a pairing code (and the token it mints) belongs to."""
    try:
        from homeassistant.auth.const import GROUP_ID_ADMIN
    except ImportError:  # pragma: no cover
        GROUP_ID_ADMIN = "system-admin"

    users = await hass.auth.async_get_users()
    humans = [u for u in users if u.is_active and not u.system_generated]
    for u in humans:
        if u.is_owner:
            return u
    for u in humans:
        if any(g.id == GROUP_ID_ADMIN for g in u.groups):
            return u
    return humans[0] if humans else None


async def _async_has_paired_app(hass: HomeAssistant) -> bool:
    """True once any Nebula app holds a long-lived token (`Nebula: <device>`)."""
    for user in await hass.auth.async_get_users():
        for tok in user.refresh_tokens.values():
            if (tok.client_name or "").startswith(PAIR_TOKEN_PREFIX):
                return True
    return False


@callback
def _qr_path(hass: HomeAssistant) -> str:
    """Address of the QR picture that works without signing in, for as long as its code does. The picture holds the
    code, and the code is worth a full access token, so only someone signed in may be handed this address."""
    return async_sign_path(
        hass,
        f"/api/nebula/pair_qr?t={int(time.time())}",
        timedelta(seconds=PAIR_CODE_TTL),
        use_content_user=True,
    )


async def _async_raise_pairing_notification(
    hass: HomeAssistant, *, regenerate: bool = False, owner_id: str | None = None
) -> str | None:
    """Mint a QR pairing code (if needed) and (re)raise the notification.

    `owner_id` is the user the minted token will belong to; defaults to the
    household owner so the poster works for whoever walks up to it.
    """
    manager = _manager_for(hass)
    if manager is None:
        return None

    code = None if regenerate else manager.active_qr_code()
    if code is None:
        if owner_id is None:
            owner = await _async_pairing_owner(hass)
            owner_id = owner.id if owner else None
        if owner_id is None:
            _LOGGER.warning("Nebula: no user to own a pairing code")
            return None
        code = manager.new_qr_code(owner_id, ttl=PAIR_CODE_TTL)

    host, port = await async_lan_host_port(hass)
    uri = pair_uri(host, port, code, hass.config.location_name)
    mins = PAIR_CODE_TTL // 60
    message = (
        "Open **Nebula Home** on your phone and scan this — no Developer Tools needed.\n\n"
        f"![Nebula pairing QR]({_qr_path(hass)})\n\n"
        f"Manual code: **{code}**  (valid ~{mins} min · single use)\n\n"
        f"Or tap on the phone: [{uri}]({uri})"
    )
    persistent_notification.async_create(
        hass,
        message,
        title="Pair the Nebula app",
        notification_id=NOTIFY_PAIRING,
    )
    return code


async def _async_setup_pairing_notification(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Raise the QR on first run; clear it once an app has paired / connected."""
    if await _async_has_paired_app(hass):
        persistent_notification.async_dismiss(hass, NOTIFY_PAIRING)
    else:
        await _async_raise_pairing_notification(hass)

    @callback
    def _on_clients_changed(_entry_id: str) -> None:
        manager = _manager_for(hass)
        if manager and "app" in manager.connected_kinds():
            persistent_notification.async_dismiss(hass, NOTIFY_PAIRING)

    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_CLIENTS_CHANGED, _on_clients_changed)
    )


@callback
def _bind_voice(
    hass: HomeAssistant, entry: ConfigEntry, panel: PanelChannel, device_id: str
) -> None:
    """Make HA's voice intents work *on the panel*:

    * expose Nebula's media player to the conversation agent so "play <song>"
      has a target, and
    * register a timer handler for the panel device so HA stops answering
      "this device is not able to set or manage timers/alarms" — timer events
      are forwarded down to the panel so it can show/ring them.
    """
    # --- expose the media player to Assist -------------------------------------
    try:
        from homeassistant.components.homeassistant.exposed_entities import (
            async_expose_entity,
        )

        ent_reg = er.async_get(hass)
        mp_id = ent_reg.async_get_entity_id(
            "media_player", DOMAIN, f"{entry.entry_id}_media_player"
        )
        if mp_id:
            for assistant in ("conversation", "cloud.alexa", "cloud.google_assistant"):
                try:
                    async_expose_entity(hass, assistant, mp_id, assistant == "conversation")
                except Exception:  # noqa: BLE001
                    pass
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Nebula: could not auto-expose media_player", exc_info=True)

    # --- timer / alarm handler ----------------------------------------------------
    try:
        from homeassistant.components.intent import async_register_timer_handler
    except ImportError:
        _LOGGER.debug("Nebula: this HA has no timer intent support")
        return

    @callback
    def _on_timer(event, timer) -> None:
        ev = getattr(event, "value", str(event)).lower()
        label = getattr(timer, "name", None) or ""
        if ev in ("started", "updated"):
            secs = int(getattr(timer, "seconds_left", 0) or getattr(timer, "seconds", 0) or 0)
            if secs <= 0:
                return
            hass.async_create_task(
                panel.send_command("timer_add", seconds=secs, label=label)
            )
        elif ev in ("cancelled", "finished"):
            hass.async_create_task(panel.send_command("timer_cancel"))

    try:
        entry.async_on_unload(
            async_register_timer_handler(hass, device_id, _on_timer)
        )
        _LOGGER.info("Nebula: timer handler registered for panel device %s", device_id)
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Nebula: could not register timer handler", exc_info=True)


def _async_register_services(hass: HomeAssistant) -> None:
    """`nebula.pair_code` — get a pairing PIN without needing the panel."""

    async def _pair_code(call: ServiceCall) -> ServiceResponse:
        manager = _manager_for(hass)
        if manager is None:
            return {"error": "unavailable"}
        # Whoever ran this owns the minted token — but a service call with no
        # attributable person (an automation, e.g. the webhook rule the Nebula
        # Home apps use to ask for a fresh code from their Connect screen) has
        # no context.user_id at all. Fall back to the household owner, same as
        # _async_raise_pairing_notification already does for its own owner_id.
        owner_id = call.context.user_id
        if owner_id is None:
            owner = await _async_pairing_owner(hass)
            if owner is None:
                return {"error": "unavailable"}
            owner_id = owner.id
        # Rotate the QR poster's code and re-raise it with the new value.
        code = await _async_raise_pairing_notification(
            hass, regenerate=True, owner_id=owner_id
        )
        if code is None:
            code = manager.new_pin(owner_id)
            persistent_notification.async_create(
                hass,
                f"Enter this in the Nebula app within 5 minutes:\n\n# {code}",
                title="Nebula pairing PIN",
                notification_id="nebula_pair_code",
            )
        return {"pin": code, "expires_in": PAIR_CODE_TTL, "qr": _qr_path(hass)}

    hass.services.async_register(
        DOMAIN,
        "pair_code",
        _pair_code,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    async def _spotify_unlink(_call: ServiceCall) -> None:
        link = hass.data.get(DOMAIN, {}).get("spotify")
        if link is not None:
            await link.async_unlink()

    hass.services.async_register(
        DOMAIN, "spotify_unlink", _spotify_unlink, schema=vol.Schema({})
    )

    async def _panel_command(call: ServiceCall) -> None:
        """Send a raw command frame down to the panel over its WebSocket.

        `action` picks the panel handler (transport, volume, source, play_query,
        timer_add, timer_pause, timer_cancel, alarm_add, alarm_cancel, dismiss, …); every
        other field is passed through as-is. Used by voice automations that used
        to poke the panel through the now-retired HA Companion app.

        This bypasses HA's normal entity/service permission model entirely (it
        forwards straight to the panel's WebSocket, not through
        `hass.services.async_call`'s ACL checks), so a direct call from a
        signed-in user must be an admin. Automations/scripts carry no user
        context at all (`context.user_id is None`) and are trusted the same
        way they always have been — this only blocks a non-admin household
        member's own token from pushing raw commands to the one shared panel.
        """
        if call.context.user_id is not None:
            user = await hass.auth.async_get_user(call.context.user_id)
            if user is None or not user.is_admin:
                _LOGGER.warning("nebula.panel_command: refused for non-admin caller")
                return
        panel = hass.data.get(DOMAIN, {}).get(DATA_PANEL)
        if panel is None:
            _LOGGER.warning("nebula.panel_command: no panel channel")
            return
        data = dict(call.data)
        action = data.pop("action")
        ok = await panel.send_command(action, **data)
        if not ok:
            _LOGGER.warning("nebula.panel_command: panel offline, dropped %s", action)

    hass.services.async_register(
        DOMAIN,
        "panel_command",
        _panel_command,
        schema=vol.Schema(
            {vol.Required("action"): cv.string}, extra=vol.ALLOW_EXTRA
        ),
    )


async def _async_register_sidebar_panel(hass: HomeAssistant) -> None:
    """Serve nebula-panel.js and add "Nebula" to the sidebar — a stopgap
    Nebula Home UI inside the stock frontend/app for people without the
    native app yet, and the landing page a panel's own QR opens once it has
    discovered this HA instance (see NebulaPairConfirmView in api.py)."""
    static_dir = Path(__file__).parent / "panel_frontend"
    url_path = "/nebula_static/nebula-panel.js"
    try:
        from homeassistant.components.http import StaticPathConfig

        await hass.http.async_register_static_paths(
            [StaticPathConfig(url_path, str(static_dir / "nebula-panel.js"), cache_headers=False)]
        )
    except ImportError:
        # Older Home Assistant: register_static_path is sync, no StaticPathConfig.
        hass.http.register_static_path(
            url_path, str(static_dir / "nebula-panel.js"), cache_headers=False
        )

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="nebula",
        webcomponent_name="nebula-panel",
        sidebar_title="Nebula",
        sidebar_icon="mdi:apps",
        # ?v= busts browser/companion-app caches when an update ships a new file.
        module_url=f"{url_path}?v={(await async_get_integration(hass, DOMAIN)).version}",
        embed_iframe=False,
        require_admin=False,
    )


async def _async_advertise(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Publish `_nebula._tcp` so the app can find this instance with no typing."""
    try:
        from zeroconf import ServiceInfo

        aiozc = await zeroconf.async_get_async_instance(hass)
        try:
            base_url = network.get_url(
                hass, allow_internal=True, allow_external=False, prefer_external=False
            )
        except network.NoURLAvailableError:
            base_url = network.get_url(hass, allow_external=True)

        port = hass.http.server_port or 8123
        host_ip = await async_get_source_ip(hass)
        instance = hass.config.location_name or "Home Assistant"

        from .manager import remote_ui_url

        props = {
            "base_url": base_url,
            "uuid": entry.entry_id,
            "location": instance,
            "auth": "pin",           # POST /api/nebula/pair
            "app_path": "/api/websocket",   # then: nebula/subscribe
            "panel_path": "/api/nebula/panel",
            "version": "0.7.0",
        }
        cloud = remote_ui_url(hass)
        if cloud:
            props["remote_url"] = cloud   # reachable from off-LAN via Nabu Casa

        info = ServiceInfo(
            ZEROCONF_TYPE,
            name=f"{instance}.{ZEROCONF_TYPE}",
            addresses=[socket.inet_aton(host_ip)] if host_ip else [],
            port=port,
            properties=props,
            server=f"nebula-{entry.entry_id[:8]}.local.",
        )
        await aiozc.async_register_service(info, allow_name_change=True)
        hass.data[DOMAIN]["_zc_info"] = info
        _LOGGER.debug("Advertised %s at %s", ZEROCONF_TYPE, base_url)
    except Exception:  # noqa: BLE001 - discovery is best-effort
        _LOGGER.warning("Nebula: could not advertise over zeroconf", exc_info=True)
