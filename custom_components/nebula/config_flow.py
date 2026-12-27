"""Config + options flow for Nebula.

Adding the integration opens a setup checklist (setup_check.py) that shows
what's done, missing or optional and fixes the missing parts in one step each.
Configure opens a short menu: the same checklist, Voice & Nebula Assist,
Spotify, and Panels & pairing.
"""

from __future__ import annotations

import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from . import setup_check as sc
from .const import (
    CONF_ASSIST_ENABLED,
    CONF_ASSIST_FALLBACK_AGENT,
    CONF_ASSIST_LOCAL_FIRST,
    CONF_ASSIST_PERSONA,
    CONF_CAMERAS,
    CONF_PANEL_TOKEN,
    CONF_RING_CRITICAL,
    CONF_RING_TARGETS,
    CONF_SPOTIFY_CLIENT_ID,
    CONF_SPOTIFY_CLIENT_SECRET,
    CONF_WEBAPP_URL,
    DEFAULT_PERSONA,
    DOMAIN,
)

AUTO = "auto"


def _select(options: list[dict[str, str]]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
    )


class _SetupSteps:
    """Checklist steps shared by the config flow and the options flow."""

    _opts: dict[str, Any]

    def _entry_or_none(self) -> ConfigEntry | None:
        return None

    async def _done(self) -> FlowResult:
        raise NotImplementedError

    async def async_step_checklist(self, user_input=None) -> FlowResult:
        items = sc.checklist(self.hass, self._entry_or_none())
        todo = {i["id"]: i for i in items if i["state"] != sc.OK}
        menu = []
        if "voice" in todo:
            menu.append("make_voice")
        if "speech" in todo and todo["speech"]["action"]:
            menu.append("use_speech" if todo["speech"]["action"] == "run" else "need_speech")
        if "assist" in todo:
            menu.append("make_assist" if todo["assist"]["action"] == "run" else "need_google")
        if "spotify" in todo:
            menu.append("spotify")
        menu.append("finish")
        return self.async_show_menu(
            step_id="checklist",
            menu_options=menu,
            description_placeholders={"status": sc.checklist_markdown(items)},
        )

    async def async_step_finish(self, user_input=None) -> FlowResult:
        return await self._done()

    async def async_step_make_voice(self, user_input=None) -> FlowResult:
        if user_input is not None:
            await sc.async_create_voice(
                self.hass, sc.agent_id(self.hass, self._entry_or_none()), user_input["make_default"]
            )
            return await self.async_step_checklist()
        stt = sc.speech_engine(self.hass)
        tts = sc._pick(self.hass.states.async_entity_ids("tts"), "piper", "cloud")
        return self.async_show_form(
            step_id="make_voice",
            data_schema=vol.Schema({vol.Optional("make_default", default=True): bool}),
            description_placeholders={
                "stt": stt or "none (typing only)",
                "tts": tts or "none (text answers only)",
            },
        )

    async def async_step_need_speech(self, user_input=None) -> FlowResult:
        if user_input is not None:
            return await self.async_step_checklist()
        return self.async_show_form(step_id="need_speech", data_schema=vol.Schema({}))

    async def async_step_use_speech(self, user_input=None) -> FlowResult:
        if user_input is not None:
            await sc.async_use_speech(self.hass, sc.agent_id(self.hass, self._entry_or_none()))
            return await self.async_step_checklist()
        stt = sc.speech_engine(self.hass)
        state = self.hass.states.get(stt) if stt else None
        return self.async_show_form(
            step_id="use_speech",
            data_schema=vol.Schema({}),
            description_placeholders={"stt": state.name if state else "none"},
        )

    async def async_step_need_google(self, user_input=None) -> FlowResult:
        if user_input is not None:
            return await self.async_step_checklist()
        return self.async_show_form(step_id="need_google", data_schema=vol.Schema({}))

    async def async_step_make_assist(self, user_input=None) -> FlowResult:
        if user_input is not None:
            if not await sc.async_create_assist(
                self.hass, user_input["name"], user_input["model"], user_input["search"]
            ):
                return await self.async_step_need_google()
            return await self.async_step_checklist()
        default_model = sc.google_model_default()
        return self.async_show_form(
            step_id="make_assist",
            data_schema=vol.Schema({
                vol.Required("name", default="Nebula Assist"): str,
                vol.Required("model", default=default_model): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[default_model], custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional("search", default=False): bool,
            }),
        )

    async def async_step_spotify(self, user_input=None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            cid = (user_input.get(CONF_SPOTIFY_CLIENT_ID) or "").strip()
            secret = (user_input.get(CONF_SPOTIFY_CLIENT_SECRET) or "").strip() or self._opts.get(
                CONF_SPOTIFY_CLIENT_SECRET, ""
            )
            if user_input.get("unlink"):
                link = self.hass.data.get(DOMAIN, {}).get("spotify")
                if link is not None:
                    await link.async_unlink()
            if cid and not secret:
                errors[CONF_SPOTIFY_CLIENT_SECRET] = "required"
            elif cid and not await sc.async_test_spotify(self.hass, cid, secret):
                errors["base"] = "spotify_rejected"
            else:
                self._opts[CONF_SPOTIFY_CLIENT_ID] = cid
                self._opts[CONF_SPOTIFY_CLIENT_SECRET] = secret if cid else ""
                return await self._after_spotify()

        base = sc.external_url(self.hass)
        link = self.hass.data.get(DOMAIN, {}).get("spotify")
        snap = link.snapshot() if link is not None else {}
        user = snap.get("user") or {}
        schema: dict[Any, Any] = {
            vol.Optional(
                CONF_SPOTIFY_CLIENT_ID, default=self._opts.get(CONF_SPOTIFY_CLIENT_ID, "")
            ): str,
            # Never echo the stored secret back; blank keeps it.
            vol.Optional(CONF_SPOTIFY_CLIENT_SECRET, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
        if snap.get("linked"):
            schema[vol.Optional("unlink", default=False)] = bool
        return self.async_show_form(
            step_id="spotify",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={
                "linked": (
                    f"✅ Linked as **{user.get('name')}**"
                    + (" (Premium)" if user.get("product") == "premium" else "")
                    if snap.get("linked")
                    else "⬜ Not linked yet"
                ),
                "reachable": (
                    f"✅ Home Assistant is reachable from the internet: {base}"
                    if base
                    else "❌ Home Assistant has no external HTTPS address. Turn on remote access in "
                    "Home Assistant Cloud, or set an external URL in Settings → System → Network."
                ),
                "dashboard": "https://developer.spotify.com/dashboard",
                "redirect_uri": sc.spotify_redirect(self.hass),
            },
        )

    async def _after_spotify(self) -> FlowResult:
        return await self.async_step_checklist()


class NebulaConfigFlow(_SetupSteps, ConfigFlow, domain=DOMAIN):
    """Add Nebula → setup checklist → entry created on Finish."""

    VERSION = 1

    def __init__(self) -> None:
        self._opts = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self.async_step_checklist()

    async def _done(self) -> FlowResult:
        return self.async_create_entry(title="Nebula", data={}, options=self._opts)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NebulaOptionsFlow()


class NebulaOptionsFlow(_SetupSteps, OptionsFlow):
    """Configure → menu of short pages."""

    # `self.config_entry` is provided by the base OptionsFlow — do not assign it
    # (newer Home Assistant makes it a read-only property and setting it raises).

    _show_key = False

    def _entry_or_none(self) -> ConfigEntry | None:
        return self.config_entry

    async def _done(self) -> FlowResult:
        return self.async_create_entry(title="", data=self._opts)

    async def _after_spotify(self) -> FlowResult:
        return await self._done()

    async def async_step_init(self, user_input=None) -> FlowResult:
        self._opts = dict(self.config_entry.options)
        items = sc.checklist(self.hass, self.config_entry)
        done, total = sc.progress(items)
        state = {i["id"]: i for i in items}
        return self.async_show_menu(
            step_id="init",
            menu_options=["checklist", "voice_assist", "spotify", "panels", "cameras", "ring_alerts"],
            description_placeholders={
                "progress": f"{done} of {total} done",
                "assist": state["assist"]["detail"],
                "spotify": state["spotify"]["detail"],
            },
        )

    async def async_step_voice_assist(self, user_input=None) -> FlowResult:
        hass = self.hass
        if user_input is not None:
            if (pid := user_input.get("pipeline")) and pid != sc.preferred_pipeline(hass):
                sc.set_preferred_pipeline(hass, pid)
            agent = user_input[CONF_ASSIST_FALLBACK_AGENT]
            self._opts.update({
                CONF_ASSIST_ENABLED: user_input[CONF_ASSIST_ENABLED],
                CONF_ASSIST_FALLBACK_AGENT: "" if agent == AUTO else agent,
                CONF_ASSIST_LOCAL_FIRST: user_input[CONF_ASSIST_LOCAL_FIRST],
                CONF_ASSIST_PERSONA: (user_input.get(CONF_ASSIST_PERSONA) or DEFAULT_PERSONA).strip(),
            })
            return await self._done()

        agents = sc.answer_agents(hass, sc.agent_id(hass, self.config_entry))
        current = self._opts.get(CONF_ASSIST_FALLBACK_AGENT) or AUTO
        if current != AUTO and current not in {a["value"] for a in agents}:
            current = AUTO  # was an agent that can control devices, or it's gone
        schema: dict[Any, Any] = {}
        if pipes := sc.pipeline_choices(hass):
            schema[vol.Required("pipeline", default=sc.preferred_pipeline(hass))] = _select(pipes)
        schema.update({
            vol.Optional(CONF_ASSIST_ENABLED, default=self._opts.get(CONF_ASSIST_ENABLED, True)): bool,
            vol.Required(CONF_ASSIST_FALLBACK_AGENT, default=current): _select(
                [{"value": AUTO, "label": "Automatic"}] + agents
            ),
            vol.Optional(
                CONF_ASSIST_LOCAL_FIRST, default=self._opts.get(CONF_ASSIST_LOCAL_FIRST, True)
            ): bool,
            vol.Optional(
                CONF_ASSIST_PERSONA, default=self._opts.get(CONF_ASSIST_PERSONA, DEFAULT_PERSONA)
            ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
        })
        return self.async_show_form(step_id="voice_assist", data_schema=vol.Schema(schema))

    async def async_step_ring_alerts(self, user_input=None) -> FlowResult:
        from . import ring_alerts

        if user_input is not None:
            self._opts[CONF_RING_TARGETS] = list(user_input.get(CONF_RING_TARGETS) or [])
            self._opts[CONF_RING_CRITICAL] = user_input[CONF_RING_CRITICAL]
            return await self._done()
        phones = [
            {"value": p["id"], "label": " · ".join(x for x in (p["name"], p["owner"], p["model"]) if x)}
            for p in await ring_alerts.phones(self.hass)
        ]
        current = [p["value"] for p in phones if p["value"] in self._opts.get(CONF_RING_TARGETS, [])]
        return self.async_show_form(
            step_id="ring_alerts",
            data_schema=vol.Schema({
                vol.Optional(CONF_RING_TARGETS, default=current): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=phones, multiple=True, mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(CONF_RING_CRITICAL, default=self._opts.get(CONF_RING_CRITICAL, True)): bool,
            }),
            description_placeholders={"count": str(len(phones))},
        )

    async def async_step_cameras(self, user_input=None) -> FlowResult:
        from . import cameras

        if user_input is not None:
            self._opts[CONF_CAMERAS] = list(user_input.get(CONF_CAMERAS) or [])
            return await self._done()
        found = cameras.live_cameras(self.hass)
        # A chosen camera that is missing right now stays chosen.
        for gone in self._opts.get(CONF_CAMERAS) or []:
            found.setdefault(gone, gone)
        return self.async_show_form(
            step_id="cameras",
            data_schema=vol.Schema({
                vol.Optional(CONF_CAMERAS, default=self._opts.get(CONF_CAMERAS) or []): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[{"value": k, "label": v} for k, v in found.items()],
                        multiple=True, mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }),
            description_placeholders={"count": str(len(found))},
        )

    async def async_step_panels(self, user_input=None) -> FlowResult:
        from . import _async_raise_pairing_notification, _manager_for

        token = self._opts.get(CONF_PANEL_TOKEN, "")
        if user_input is not None:
            if user_input.get("show_key") and not self._show_key:
                self._show_key = True
                return await self.async_step_panels()
            if user_input.get("new_code"):
                await _async_raise_pairing_notification(self.hass, regenerate=True)
            if user_input.get("regenerate"):
                token = secrets.token_hex(16)
            self._opts[CONF_PANEL_TOKEN] = token
            self._opts[CONF_WEBAPP_URL] = (user_input.get(CONF_WEBAPP_URL) or "").strip().rstrip("/")
            return await self._done()

        manager = _manager_for(self.hass)
        code = manager.active_qr_code() if manager else None
        shown = token if self._show_key or len(token) < 12 else f"{token[:4]} •••• •••• {token[-4:]}"
        return self.async_show_form(
            step_id="panels",
            data_schema=vol.Schema({
                vol.Optional("new_code", default=False): bool,
                vol.Optional("show_key", default=self._show_key): bool,
                vol.Optional("regenerate", default=False): bool,
                vol.Optional(
                    CONF_WEBAPP_URL,
                    description={"suggested_value": self._opts.get(CONF_WEBAPP_URL, "")},
                ): str,
            }),
            description_placeholders={
                "code": f"**{code[:3]} {code[3:]}**" if code else "none right now",
                "token": shown or "(made when Nebula starts)",
            },
        )
