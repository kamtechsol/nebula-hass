"""First-run checklist: what Nebula needs from Home Assistant, plus one-tap fixes.

Shared by the config flow, the options flow and the sidebar page
(`nebula/setup_status` / `nebula/setup_action`).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any

import aiohttp

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, network
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import language as language_util

from . import voice_test
from .const import CONF_SPOTIFY_CLIENT_ID, DEFAULT_PERSONA, DOMAIN

NEBULA_AGENT = "conversation.nebula"
BUILTIN_AGENT = "conversation.home_assistant"
GOOGLE = "google_generative_ai_conversation"
OTA = "nebula_ota"
OTA_REPO = "https://github.com/kamtechsol/nebula-ota-hass"
ADD_WYOMING = "/config/integrations/dashboard/add?domain=wyoming"
HFC_VOICE = "en_US-hfc_female-medium"

OK, MISSING, ATTENTION, TODO = "ok", "missing", "attention", "todo"


def agent_id(hass: HomeAssistant, entry: ConfigEntry | None) -> str:
    """The Nebula agent's entity id (it may have been renamed)."""
    if entry is not None:
        found = er.async_get(hass).async_get_entity_id(
            "conversation", DOMAIN, f"{entry.entry_id}_conversation"
        )
        if found:
            return found
    return NEBULA_AGENT


def _pipelines(hass: HomeAssistant) -> list:
    from homeassistant.components.assist_pipeline.pipeline import async_get_pipelines

    return async_get_pipelines(hass)


def voice_pipeline(hass: HomeAssistant, agent: str):
    """The first voice assistant that talks to Nebula, or None."""
    return next((p for p in _pipelines(hass) if p.conversation_engine == agent), None)


def speech_engine(hass: HomeAssistant) -> str | None:
    """The speech-to-text engine Nebula would use, or None if there isn't one."""
    return _pick(hass.states.async_entity_ids("stt"), "whisper", "cloud")


def _language(hass: HomeAssistant, domain: str, entity_id: str | None) -> str | None:
    """HA's language as this engine spells it (Google wants "en-US", Whisper "en")."""
    if entity_id is None:
        return None
    component = hass.data.get("entity_components", {}).get(domain)
    engine = component.get_entity(entity_id) if component else None
    found = engine and language_util.matches(
        hass.config.language, engine.supported_languages, country=hass.config.country
    )
    return found[0] if found else hass.config.language


def pipeline_choices(hass: HomeAssistant) -> list[dict[str, str]]:
    return [{"value": p.id, "label": p.name} for p in _pipelines(hass)]


def preferred_pipeline(hass: HomeAssistant) -> str | None:
    from homeassistant.components.assist_pipeline.pipeline import KEY_ASSIST_PIPELINE

    return hass.data[KEY_ASSIST_PIPELINE].pipeline_store.async_get_preferred_item()


def set_preferred_pipeline(hass: HomeAssistant, pipeline_id: str) -> None:
    from homeassistant.components.assist_pipeline.pipeline import KEY_ASSIST_PIPELINE

    hass.data[KEY_ASSIST_PIPELINE].pipeline_store.async_set_preferred_item(pipeline_id)


def answer_agents(hass: HomeAssistant, exclude: str = NEBULA_AGENT) -> list[dict[str, str]]:
    """Conversation agents that can't control devices — the only kind Nebula
    Assist is allowed to hand questions to."""
    out = []
    for ent in er.async_get(hass).entities.values():
        if ent.domain != "conversation" or ent.disabled or ent.entity_id in (BUILTIN_AGENT, exclude):
            continue
        state = hass.states.get(ent.entity_id)
        if state is None:
            continue
        if (state.attributes.get("supported_features") or 0) & conversation.ConversationEntityFeature.CONTROL:
            continue
        out.append({"value": ent.entity_id, "label": state.name})
    return out


def _google_entry(hass: HomeAssistant) -> ConfigEntry | None:
    return next(
        (e for e in hass.config_entries.async_entries(GOOGLE) if e.state is ConfigEntryState.LOADED),
        None,
    )


def external_url(hass: HomeAssistant) -> str | None:
    try:
        return network.get_url(
            hass, allow_internal=False, allow_external=True, prefer_external=True, require_ssl=True
        ).rstrip("/")
    except network.NoURLAvailableError:
        return None


def spotify_redirect(hass: HomeAssistant) -> str:
    base = external_url(hass)
    return (base or "https://<your external Home Assistant address>") + "/api/nebula/spotify/callback"


def _speech(name: str, test: dict[str, Any] | None) -> dict[str, Any]:
    """Speech recognition once it's chosen: what the last voice test found, if there was one."""
    item = dict(id="speech", state=OK, title="Speech recognition", test=True, detail=f"Uses {name}. Not tested yet")
    if test is None:
        return item
    if not test["ok"]:
        heard = f"It heard “{test['heard']}”" if test["heard"] else "It heard nothing"
        return item | dict(state=ATTENTION, tested=True, detail=f"{name} didn't understand the test. {heard}")
    if test["seconds"] > voice_test.SLOW:
        tip = "A faster computer for Whisper" if "whisper" in name.lower() else "Whisper on a computer at home"
        return item | dict(tested=True, slow=True,
                           detail=f"{name} works, but took {test['seconds']:g} seconds. {tip} could be quicker")
    return item | dict(tested=True, detail=f"{name} works. It took {test['seconds']:g} seconds")


def _updates(hass: HomeAssistant) -> str:
    """Nebula OTA being installed says nothing about it having an update to give."""
    stores = [d["store"] for d in hass.data.get(OTA, {}).values() if isinstance(d, dict) and "store" in d]
    if stores and not any(store.builds_for(device) for store in stores for device in store.devices()):
        return "Installed. No updates loaded yet"
    return "Panels can get software updates"


def checklist(hass: HomeAssistant, entry: ConfigEntry | None) -> list[dict[str, Any]]:
    """Each item: id, state, title, detail, required, action (run | open | None)."""
    agent = agent_id(hass, entry)
    items: list[dict[str, Any]] = []

    if entry is None:
        items.append(dict(id="agent", state=OK, title="Nebula voice agent",
                          detail=f"{NEBULA_AGENT} is created when you finish"))
    elif hass.states.get(agent):
        items.append(dict(id="agent", state=OK, title="Nebula voice agent", detail=f"{agent} is ready"))
    else:
        items.append(dict(id="agent", state=MISSING, title="Nebula voice agent",
                          detail="Not loaded — reload the Nebula integration"))

    if (p := voice_pipeline(hass, agent)) is not None:
        items.append(dict(id="voice", state=OK, title="Voice assistant", detail=f"“{p.name}” uses Nebula"))
    else:
        items.append(dict(id="voice", state=MISSING, title="Voice assistant", action="run",
                          detail="No voice assistant uses Nebula yet, so the panel can't hear you"))

    stt = speech_engine(hass)
    stt_name = (s := hass.states.get(stt)) and s.name if stt else None
    if p is not None and p.stt_engine:
        used = hass.states.get(p.stt_engine)
        items.append(_speech(used.name if used else p.stt_engine, voice_test.last_result(hass, p.stt_engine)))
    elif stt is None:
        items.append(dict(id="speech", state=MISSING, title="Speech recognition", action="open", url=ADD_WYOMING,
                          detail="Nebula can't understand speech yet. Add Whisper through the Wyoming integration"))
    elif p is not None:
        items.append(dict(id="speech", state=ATTENTION, title="Speech recognition", action="run",
                          detail=f"Nebula can't understand speech yet. {stt_name} is ready to use"))
    else:
        items.append(dict(id="speech", state=TODO, title="Speech recognition",
                          detail=f"{stt_name} will be used when you create the voice assistant"))

    agents = answer_agents(hass, agent)
    if agents:
        items.append(dict(id="assist", state=OK, title="Nebula Assist",
                          detail=f"Answers with {agents[0]['label']}"))
    elif _google_entry(hass) is not None:
        items.append(dict(id="assist", state=ATTENTION, title="Nebula Assist", action="run",
                          detail="Google Generative AI is installed, but there's no answer-only agent for Nebula to use"))
    else:
        items.append(dict(id="assist", state=MISSING, title="Nebula Assist", action="open",
                          url="/config/integrations/dashboard/add?domain=" + GOOGLE,
                          detail="Add the Google Generative AI integration first"))

    hacs = "hacs" in hass.config.components
    if hass.config_entries.async_entries(OTA):
        items.append(dict(id="ota", state=OK, title="Nebula OTA", detail=_updates(hass)))
    else:
        items.append(dict(id="ota", state=MISSING, title="Nebula OTA", action="open",
                          url="/hacs/dashboard" if hacs else "/marketplace",
                          detail=f"In {'HACS' if hacs else 'the Marketplace, choose Add from link and'} add {OTA_REPO}, "
                                 "then install and set it up so panels can get updates"))

    link = hass.data.get(DOMAIN, {}).get("spotify")
    snap = link.snapshot() if link is not None else {}
    if snap.get("linked"):
        user = snap.get("user") or {}
        items.append(dict(id="spotify", state=OK, required=False, title="Spotify",
                          detail=f"Linked as {user.get('name')}" + (" · Premium" if user.get("product") == "premium" else "")))
    elif snap.get("configured") or (entry and entry.options.get(CONF_SPOTIFY_CLIENT_ID)):
        items.append(dict(id="spotify", state=TODO, required=False, title="Spotify", action="open",
                          detail="Ready — sign in from the panel or the Nebula app"))
    else:
        items.append(dict(id="spotify", state=TODO, required=False, title="Spotify", action="open",
                          detail="Sign in once, play on any panel"))
    from . import camera_setup

    items.append(camera_setup.step(hass, entry))
    for it in items:
        it.setdefault("required", True)
        it.setdefault("action", None)
    return items


_EMOJI = {OK: "✅", MISSING: "❌", ATTENTION: "⚠️", TODO: "⬜"}


def checklist_markdown(items: list[dict[str, Any]]) -> str:
    return "\n\n".join(
        f"{_EMOJI[i['state']]} **{i['title']}{'' if i['required'] else ' (optional)'}** — {i['detail']}"
        for i in items
    )


def progress(items: list[dict[str, Any]]) -> tuple[int, int]:
    req = [i for i in items if i["required"]]
    return sum(i["state"] == OK for i in req), len(req)


def _pick(ids: list[str], *prefer: str) -> str | None:
    for word in prefer:
        if found := next((i for i in ids if word in i), None):
            return found
    return ids[0] if ids else None


async def async_create_voice(hass: HomeAssistant, agent: str, make_default: bool = True):
    """Create a voice assistant wired to Nebula: Whisper/cloud speech-to-text,
    the Nebula agent, Piper (Nebula's own voice) or cloud text-to-speech."""
    from homeassistant.components.assist_pipeline.pipeline import KEY_ASSIST_PIPELINE

    stt = speech_engine(hass)
    tts = _pick(hass.states.async_entity_ids("tts"), "piper", "cloud")
    lang = hass.config.language
    piper_en = bool(tts and "piper" in tts and lang.startswith("en"))
    store = hass.data[KEY_ASSIST_PIPELINE].pipeline_store
    item = await store.async_create_item({
        "name": "Nebula",
        "language": lang,
        "conversation_engine": agent,
        "conversation_language": "*",
        "stt_engine": stt,
        "stt_language": _language(hass, "stt", stt),
        "tts_engine": tts,
        "tts_language": "en_US" if piper_en else _language(hass, "tts", tts),
        "tts_voice": HFC_VOICE if piper_en else None,
        "wake_word_entity": None,
        "wake_word_id": None,
    })
    if make_default:
        store.async_set_preferred_item(item.id)
    return item


async def async_use_speech(hass: HomeAssistant, agent: str) -> bool:
    """Give Nebula's voice assistant the speech-to-text engine it's missing."""
    from homeassistant.components.assist_pipeline.pipeline import async_update_pipeline

    pipeline, stt = voice_pipeline(hass, agent), speech_engine(hass)
    if pipeline is None or stt is None:
        return False
    await async_update_pipeline(
        hass, pipeline, stt_engine=stt, stt_language=_language(hass, "stt", stt)
    )
    return True


async def async_create_assist(
    hass: HomeAssistant, name: str = "Nebula Assist", model: str | None = None, search: bool = False
) -> bool:
    """Add an answer-only Gemini agent (no Home Assistant API = no device
    control) to the user's Google Generative AI integration."""
    from homeassistant.components.google_generative_ai_conversation.const import (
        CONF_CHAT_MODEL,
        CONF_RECOMMENDED,
        CONF_USE_GOOGLE_SEARCH_TOOL,
        RECOMMENDED_CHAT_MODEL,
    )
    from homeassistant.const import CONF_PROMPT

    google = _google_entry(hass)
    if google is None:
        return False
    hass.config_entries.async_add_subentry(google, ConfigSubentry(
        data=MappingProxyType({
            CONF_PROMPT: DEFAULT_PERSONA,
            CONF_RECOMMENDED: False,
            CONF_CHAT_MODEL: model or RECOMMENDED_CHAT_MODEL,
            CONF_USE_GOOGLE_SEARCH_TOOL: search,
        }),
        subentry_type="conversation",
        title=name or "Nebula Assist",
        unique_id=None,
    ))
    # Reload now so the new agent exists when the checklist re-checks.
    await hass.config_entries.async_reload(google.entry_id)
    return True


def google_model_default() -> str:
    from homeassistant.components.google_generative_ai_conversation.const import RECOMMENDED_CHAT_MODEL

    return RECOMMENDED_CHAT_MODEL


async def async_test_spotify(hass: HomeAssistant, client_id: str, secret: str) -> bool:
    """True if Spotify accepts this client id + secret."""
    try:
        async with async_get_clientsession(hass).post(
            "https://accounts.spotify.com/api/token",
            data={"grant_type": "client_credentials"},
            auth=aiohttp.BasicAuth(client_id, secret),
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            return resp.status == 200
    except (aiohttp.ClientError, TimeoutError):
        return False
