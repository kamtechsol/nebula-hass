"""What a brand-new home gets, with the whole integration running in a test Home Assistant.

Run: python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_new_user_fixes.py
"""
import io
import re
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import wave

import pytest
from homeassistant.components import stt
from homeassistant.core import CoreState
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nebula import pair_request, panel, search_intent, setup_check as sc, voice_test

DOMAIN = "nebula"
HOOK = f"/api/webhook/{pair_request.WEBHOOK_ID}"


@pytest.fixture
async def start(hass, enable_custom_integrations, mock_async_zeroconf, hass_admin_user):
    hass.config.language, hass.config.country = "en", "US"
    for name in ("homeassistant", "assist_pipeline"):
        assert await async_setup_component(hass, name, {})

    async def _start():
        entry = MockConfigEntry(domain=DOMAIN, title="Nebula")
        entry.add_to_hass(hass)
        with (patch("custom_components.nebula._async_register_sidebar_panel", AsyncMock()),
              patch("homeassistant.components.network.async_get_source_ip", AsyncMock(return_value="192.168.1.20"))):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
        return entry

    return _start


def notice(hass):
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications
    return _async_get_or_create_notifications(hass)["nebula_pairing"]["message"]


def code(hass):
    return re.search(r"\*\*(\d{6})\*\*", notice(hass))[1]


async def test_qr_picture_needs_a_sign_in(hass, start, hass_client_no_auth):
    await start()
    stranger = await hass_client_no_auth()
    assert (await stranger.post(HOOK)).status == 200  # anyone at home may ask for a code …
    await hass.async_block_till_done()
    assert (await stranger.get("/api/nebula/pair_qr")).status == 401  # … but not read it
    assert (await stranger.get("/api/nebula/pair_qr?t=1&authSig=made.up.one")).status == 401
    link = re.search(r"\((/api/nebula/pair_qr[^)]*)\)", notice(hass))[1]
    shown = await stranger.get(link)  # what the notification shows someone signed in
    assert (shown.status, shown.content_type) == (200, "image/png")
    said = await hass.services.async_call(DOMAIN, "pair_code", {}, blocking=True, return_response=True)
    assert (await stranger.get(said["qr"])).status == 200


async def test_new_code_button_needs_no_automation(hass, start, hass_client_no_auth):
    entry = await start()
    client = await hass_client_no_auth()
    first = code(hass)
    assert "nebula://pair?host=192.168.1.20&" in notice(hass)  # its real address, not a guess from its name
    assert await (await client.post(HOOK)).text() == ""
    second = code(hass)
    assert second != first
    await client.post(HOOK)
    assert code(hass) == second  # asking again right away can't change it while it's being typed
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert pair_request.WEBHOOK_ID not in hass.data["webhook"]


async def test_an_older_homes_automation_keeps_working(hass, start, hass_client_no_auth, caplog):
    asked = []
    hass.bus.async_listen("asked", lambda e: asked.append(e))
    automation = {"alias": "old", "triggers": [{"trigger": "webhook", "webhook_id": pair_request.WEBHOOK_ID, "local_only": True}],
                  "actions": [{"event": "asked"}]}
    assert await async_setup_component(hass, "automation", {"automation": [automation]})
    await hass.async_block_till_done()
    await start()
    client = await hass_client_no_auth()
    await client.post(HOOK)
    await hass.async_block_till_done()
    assert len(asked) == 1 and "already defined" not in caplog.text
    with patch("homeassistant.config.async_hass_config_yaml", AsyncMock(return_value={"automation": []})):
        await hass.services.async_call("automation", "reload", blocking=True)  # the automation is deleted
        await hass.async_block_till_done()
    before = code(hass)
    await client.post(HOOK)
    assert code(hass) != before and len(asked) == 1


async def test_restart_with_an_older_homes_automation(hass, start, hass_client_no_auth, caplog):
    """Nebula may load first, and must leave the webhook to the automation that comes after it."""
    asked = []
    hass.bus.async_listen("asked", lambda e: asked.append(e))
    hass.set_state(CoreState.not_running)
    await start()
    automation = {"alias": "old", "triggers": [{"trigger": "webhook", "webhook_id": pair_request.WEBHOOK_ID, "local_only": True}],
                  "actions": [{"event": "asked"}]}
    assert await async_setup_component(hass, "automation", {"automation": [automation]})
    await hass.async_start()
    await hass.async_block_till_done()
    await (await hass_client_no_auth()).post(HOOK)
    await hass.async_block_till_done()
    assert len(asked) == 1 and "already defined" not in caplog.text


async def test_own_player_is_looked_up(hass, start, hass_admin_user):
    entry = await start()
    player = er.async_get(hass).async_get_entity_id("media_player", DOMAIN, f"{entry.entry_id}_media_player")
    assert player and hass.data[DOMAIN][entry.entry_id]["manager"].build_snapshot()["player"] == player
    assert panel.empty_media()["wakeWord"] == "Hey Nebula"


def test_only_an_article_about_the_question_is_an_answer():
    ok = lambda title, q: search_intent.answers({"title": title}, q)
    assert not ok("Capital punishment in Spain", "What is the capital of Spain?")  # the reported answer
    assert not ok("Spain", "what is the capital of spain")
    assert not ok("Eiffel Tower", "how tall is the eiffel tower")
    assert not ok("Barack Obama", "who is barack obama's wife")
    for title, q in (("Kevin Hart", "Who is Kevin Hart?"), ("Black hole", "what's a black hole"), ("Eiffel Tower", "tell me about the Eiffel Tower"),
                     ("Mercury (planet)", "what is mercury"), ("Albert Einstein", "who was albert einstein")):
        assert ok(title, q), q


async def test_busy_ai_does_not_guess(hass, start):
    await start()
    agent = er.async_get(hass).async_get_entity_id("conversation", DOMAIN, f"{hass.config_entries.async_entries(DOMAIN)[0].entry_id}_conversation")
    page = {"title": "Capital punishment in Spain", "extract": "Capital punishment was abolished in Spain. It was last used in 1975."}

    async def ask(text):
        with patch.object(search_intent, "async_find_subject", AsyncMock(return_value=page)):
            got = await hass.services.async_call("conversation", "process", {"text": text, "agent_id": agent}, blocking=True, return_response=True)
        return got["response"]["speech"]["plain"]["speech"]

    assert "Finish setting up Nebula Assist" in await ask("What is the capital of Spain?")
    assert "abolished" in await ask("what is capital punishment in spain")


async def test_updates_line_is_honest(hass, start):
    await start()
    MockConfigEntry(domain="nebula_ota").add_to_hass(hass)
    line = lambda: next(i for i in sc.checklist(hass, None) if i["id"] == "ota")["detail"]
    store = NS(devices=lambda: ["checkers"], builds_for=lambda _: [])
    hass.data["nebula_ota"] = {"x": {"store": store}, "_http_registered": True}
    assert line() == "Installed. No updates loaded yet"
    store.builds_for = lambda _: ["a build"]
    assert line() == "Panels can get software updates"


# ---- Test voice


def fake_voice(data_size):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\1\0" * 16000)
    data = bytearray(buf.getvalue())
    data[40:44] = data_size  # what a streamed wav says about its length

    async def chunks():
        yield bytes(data)

    return NS(async_set_message=lambda _: None, async_stream_result=chunks)


@pytest.mark.parametrize("size", [b"\0\0\0\0", b"\xff\xff\xff\xff"])
async def test_voice(hass, start, hass_ws_client, size):
    await start()
    hass.states.async_set("stt.whisper", "unknown", {"friendly_name": "Whisper"})
    agent = sc.agent_id(hass, hass.config_entries.async_entries(DOMAIN)[0])
    await sc.async_create_voice(hass, agent)
    client = await hass_ws_client(hass)
    text, wait, got = "What time is it in the kitchen?", 0.0, []

    class Engine:
        async def async_process_audio_stream(self, metadata, stream):
            got.append(len(b"".join([c async for c in stream])))
            return stt.SpeechResult(text, stt.SpeechResultState.SUCCESS if text is not None else stt.SpeechResultState.ERROR)

    async def run(engine=Engine()):
        ticks = iter([0.0, wait])
        with (patch("homeassistant.components.tts.async_default_engine", return_value="tts.piper"),
              patch("homeassistant.components.tts.async_create_stream", return_value=fake_voice(size)),
              patch("homeassistant.components.stt.async_get_speech_to_text_engine", return_value=engine),
              patch.object(voice_test, "time", NS(monotonic=lambda: next(ticks)))):
            await client.send_json_auto_id({"type": "nebula/setup_action", "action": "test_voice"})
            res = (await client.receive_json())["result"]
        return res, next(i for i in res["items"] if i["id"] == "speech")

    before = next(i for i in sc.checklist(hass, hass.config_entries.async_entries(DOMAIN)[0]) if i["id"] == "speech")
    assert (before["state"], before["detail"], before["required"]) == (sc.OK, "Uses Whisper. Not tested yet", True)
    wait = 1.24
    res, row = await run()
    assert res["ok"] and got == [16000 * 2 + 32000]  # the phrase with a pause on both sides, no header
    assert (row["state"], row["detail"]) == (sc.OK, "Whisper works. It took 1.2 seconds")
    done = res["done"]
    wait = 16.0
    res, row = await run()
    assert row["slow"] and "took 16 seconds" in row["detail"] and res["done"] == done
    text = "Turn off the fan"
    res, row = await run()
    assert row["state"] == sc.ATTENTION and "“Turn off the fan”" in row["detail"] and res["done"] == done - 1
    text = None
    assert "It heard nothing" in (await run())[1]["detail"]
    assert (await run(engine=None))[1]["state"] == sc.ATTENTION


async def test_voice_with_nothing_to_speak_with(hass, start):
    await start()
    p = NS(tts_engine=None, stt_engine="stt.whisper")
    with patch("homeassistant.components.tts.async_default_engine", return_value=None):
        assert "no voice installed" in await voice_test.async_test(hass, p)
    assert voice_test.last_result(hass, "stt.whisper") is None


def test_other_languages_count_any_words():
    assert voice_test.understood("Wie spät ist es", "de-DE") and not voice_test.understood("", "de-DE")
