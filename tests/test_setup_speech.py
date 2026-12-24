"""The setup checklist's speech recognition step, in a test Home Assistant.

Run: python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_setup_speech.py
"""
from types import SimpleNamespace as NS

import pytest
from homeassistant.components.assist_pipeline.pipeline import KEY_ASSIST_PIPELINE
from homeassistant.setup import async_setup_component

from custom_components.nebula import setup_check as sc


@pytest.fixture
async def home(hass):
    hass.config.language, hass.config.country = "en", "US"
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    await hass.async_block_till_done()
    return hass


def item(hass, name):
    return next(i for i in sc.checklist(hass, None) if i["id"] == name)


def add_google_stt(hass):
    hass.states.async_set("stt.google_ai_stt", "unknown", {"friendly_name": "Google AI STT"})
    engine = NS(supported_languages=["de-DE", "en-GB", "en-US"])
    hass.data["entity_components"] = {**hass.data.get("entity_components", {}), "stt": NS(get_entity=lambda _: engine)}


async def test_missing_then_fixed(home):
    await sc.async_create_voice(home, sc.NEBULA_AGENT)
    assert item(home, "voice")["state"] == sc.OK
    s = item(home, "speech")  # the reported bug: this used to look finished
    assert (s["state"], s["action"], s["url"], s["required"]) == (sc.MISSING, "open", sc.ADD_WYOMING, True)
    assert not await sc.async_use_speech(home, sc.NEBULA_AGENT)

    add_google_stt(home)
    assert item(home, "speech")["action"] == "run"
    assert await sc.async_use_speech(home, sc.NEBULA_AGENT)
    p = sc.voice_pipeline(home, sc.NEBULA_AGENT)
    assert (p.stt_engine, p.stt_language, p.name) == ("stt.google_ai_stt", "en-US", "Nebula")
    assert item(home, "speech")["state"] == sc.OK


async def test_new_assistant_gets_the_engines_language(home):
    add_google_stt(home)
    assert item(home, "speech")["action"] is None
    await sc.async_create_voice(home, sc.NEBULA_AGENT)
    p = sc.voice_pipeline(home, sc.NEBULA_AGENT)
    assert (p.stt_engine, p.stt_language) == ("stt.google_ai_stt", "en-US")
    assert home.data[KEY_ASSIST_PIPELINE].pipeline_store.async_get_preferred_item() == p.id


async def test_ota_points_to_marketplace_without_hacs(home):
    assert item(home, "ota")["url"] == "/marketplace"
    home.config.components.add("hacs")
    assert item(home, "ota")["url"] == "/hacs/dashboard"


async def test_setup_menu_offers_the_right_step(home):
    from custom_components.nebula.config_flow import NebulaConfigFlow

    flow = NebulaConfigFlow()
    flow.hass = home
    await sc.async_create_voice(home, sc.NEBULA_AGENT)
    assert "need_speech" in (await flow.async_step_checklist())["menu_options"]
    add_google_stt(home)
    assert "use_speech" in (await flow.async_step_checklist())["menu_options"]
    assert (await flow.async_step_use_speech())["description_placeholders"] == {"stt": "Google AI STT"}
    after = await flow.async_step_use_speech({})
    assert not {"use_speech", "need_speech"} & set(after["menu_options"])
