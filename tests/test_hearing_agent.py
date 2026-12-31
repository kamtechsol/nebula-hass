"""Misheard sentences through the whole agent, in a test Home Assistant.

Run: python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_hearing_agent.py
"""
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.nebula.const import DATA_PANEL, DOMAIN


@pytest.fixture
async def say(hass, enable_custom_integrations, mock_async_zeroconf, hass_admin_user):
    hass.config.language, hass.config.country = "en", "US"
    for name in ("homeassistant", "conversation", "intent", "assist_pipeline"):
        assert await async_setup_component(hass, name, {})
    ar.async_get(hass).async_create("Kitchen")
    hass.states.async_set("light.kitchen", "off", {"friendly_name": "Kitchen Lights"})
    hass.states.async_set("lock.front", "locked", {"friendly_name": "Front Door"})
    entry = MockConfigEntry(domain=DOMAIN, title="Nebula")
    entry.add_to_hass(hass)
    with (patch("custom_components.nebula._async_register_sidebar_panel", AsyncMock()),
          patch("homeassistant.components.network.async_get_source_ip", AsyncMock(return_value="192.168.1.20"))):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    agent = next(e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "conversation" and e.platform == DOMAIN)

    async def _say(text, device_id=None):
        with patch("custom_components.nebula.search_intent.async_find_subject", AsyncMock(return_value=None)) as web:
            result = await conversation.async_converse(hass, text, None, Context(), "en", agent, device_id=device_id)
        d = result.response.as_dict()
        return d["speech"]["plain"]["speech"], d.get("data", {}).get("nebula_heard"), web.called

    return _say


async def test_a_misheard_light_is_switched(hass, say):
    on = async_mock_service(hass, "light", "turn_on")
    for text in ("turn on the kitchen lice", "turn on the kitchen lights"):
        said, heard, web = await say(text)
        assert heard is None and not web, (text, said)
    assert len(on) == 2


async def test_a_door_is_never_unlocked_on_a_guess(hass, say):
    unlock = async_mock_service(hass, "lock", "unlock")
    await say("unlock the front dorr")
    await say("unluck the front door")
    assert not unlock


async def test_the_panel_gets_its_own_command_back(hass, say):
    panel = hass.data[DOMAIN][DATA_PANEL]
    with patch.object(type(panel), "device_id", "echo"):
        for text, meant in (("open sittings", "open settings"), ("And nebula paws the music.", "pause the music"),
                            ("skip this son", "skip this song")):
            said, heard, web = await say(text, "echo")
            assert heard == meant and not web, (text, said, heard)


async def test_said_to_the_phone_it_runs_on_the_panel(hass, say):
    panel = hass.data[DOMAIN][DATA_PANEL]
    with patch.object(type(panel), "run_text", AsyncMock(return_value="Opening settings.")) as run:
        said, heard, _ = await say("open sittings")
    assert said == "Opening settings." and heard is None
    run.assert_awaited_once_with("open settings")


async def test_other_questions_still_go_on(hass, say):
    for text in ("who sings hallelujah", "what is a comet", "how do you spell present"):
        _, heard, web = await say(text, "echo")
        assert heard is None and web, text


async def test_woken_without_the_name_only_commands_count(hass, say):
    """The panel marks a turn where nobody said "Nebula": nothing of it may go out, and it gets no answer."""
    on = async_mock_service(hass, "light", "turn_on")
    agent = next(e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "conversation" and e.platform == DOMAIN)
    from custom_components.nebula import conversation as mod

    async def unnamed(text):
        with (patch("custom_components.nebula.search_intent.async_find_subject", AsyncMock(return_value=None)) as web,
              patch.object(mod.NebulaConversationEntity, "_assist_agent", return_value="conversation.cloud") as cloud,
              patch.object(mod.NebulaConversationEntity, "_converse_with_retry", AsyncMock(return_value=None)) as llm,
              patch.object(mod.NebulaConversationEntity, "_play_query", AsyncMock(return_value="Playing.")) as play,
              patch.object(mod.places, "find", AsyncMock(side_effect=AssertionError("went out"))),
              patch.object(mod.EgressLog, "record") as out):
            result = await conversation.async_converse(hass, text, "nebula-unnamed-1", Context(), "en", agent, device_id="echo")
        d = result.response.as_dict()
        assert not (web.called or cloud.called or llm.called or play.called or out.called), text
        return d["speech"]["plain"]["speech"], d.get("data", {}).get("nebula_dropped")

    for text in ("who sings hallelujah", "I told him we should leave on Friday", "what is the capital of france", "hello", "thank you",
                 "what time is it in paris", "what's the weather in chicago", "play outside for a while", "turn on the heat in the car",
                 "how old is kevin hart", "is my sister coming tonight", "call my mom"):
        said, dropped = await unnamed(text)
        assert dropped is True and said == "", (text, said)
    for text in ("turn on the kitchen lights", "turn on the kitchen lice"):
        _, dropped = await unnamed(text)
        assert not dropped, text
    assert len(on) == 2
