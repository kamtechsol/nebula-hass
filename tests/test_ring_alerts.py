"""Ring alerts end to end in a test Home Assistant with made-up phones.

Run (needs pytest-homeassistant-custom-component):
    python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_ring_alerts.py
"""
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.nebula import _reload_key, ring_alerts, websocket_api as ws
from custom_components.nebula.config_flow import NebulaOptionsFlow
from custom_components.nebula.panel import PanelChannel

ALARM = {"ringing": True, "name": "Kitchen", "alarms": [{"id": 2, "fired": True, "label": "Wake up", "timeLabel": "7:00 AM"}]}
TIMER = {"ringing": True, "name": "Kitchen", "timers": [{"id": 5, "fired": True, "label": "Pasta"}]}
QUIET = {"ringing": False, "name": "Kitchen"}


@pytest.fixture
def home(hass):
    hass.config.components.add("mobile_app")
    for name, mf, model in (("iPhone", "Apple", "iPhone17,1"), ("Pixel 8", "Google", "Pixel 8"), ("Echo Show 5", "Amzn", "Echo Show 5")):
        MockConfigEntry(domain="mobile_app", data={"device_name": name, "manufacturer": mf, "model": model}).add_to_hass(hass)
    calls = {s: async_mock_service(hass, "notify", s) for s in ("mobile_app_iphone", "mobile_app_pixel_8", "mobile_app_echo_show_5")}
    entry = MockConfigEntry(domain="nebula", options={"ring_notify_targets": ["mobile_app_iphone"]})
    entry.add_to_hass(hass)
    panel = PanelChannel("t")
    sent = []

    async def send(action, **f):
        sent.append((action, f))
        return True

    panel.send_command = send
    return entry, panel, calls, sent


def show(panel, media):
    panel._on_message({"type": "snapshot", **media})


async def later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_rings_repeats_and_clears(hass, freezer, home):
    entry, panel, calls, _ = home
    unsub = ring_alerts.async_setup(hass, entry, panel)
    got = calls["mobile_app_iphone"]
    show(panel, ALARM)
    show(panel, {**ALARM, "volume": 30})  # another update while ringing is not a new alert
    await hass.async_block_till_done()
    assert len(got) == 1
    d = got[0].data
    assert d["title"] == "Alarm · Wake up" and d["data"]["push"]["sound"]["critical"] == 1
    assert [a["title"] for a in d["data"]["actions"]] == ["Stop", "Snooze 9 min"]
    for _ in range(5):
        await later(hass, freezer, 31)
    assert [c.data["data"]["tag"] for c in got] == ["nebula_ring_0", "nebula_ring_1", "nebula_ring_2"]
    show(panel, QUIET)
    await hass.async_block_till_done()
    assert [c.data["message"] for c in got[3:]] == ["clear_notification"] * 3
    assert not calls["mobile_app_pixel_8"] and not calls["mobile_app_echo_show_5"]
    unsub()


async def test_stopping_early_ends_the_repeats(hass, freezer, home):
    entry, panel, calls, sent = home
    unsub = ring_alerts.async_setup(hass, entry, panel)
    show(panel, TIMER)
    await hass.async_block_till_done()
    hass.bus.async_fire("mobile_app_notification_action", {"action": "NEBULA_PLUS1"})
    await hass.async_block_till_done()
    assert sent == [("dismiss", {}), ("timer_add", {"seconds": 60, "label": "Pasta"})]
    show(panel, QUIET)
    await later(hass, freezer, 120)
    titles = [c.data.get("title") for c in calls["mobile_app_iphone"]]
    assert titles == ["Timer done · Pasta", None, None, None]
    unsub()


async def test_app_page(hass, home, hass_ws_client):
    entry, panel, calls, _ = home
    entry.mock_state(hass, ConfigEntryState.LOADED)
    ws.async_register_websocket(hass)
    client = await hass_ws_client(hass)

    async def ask(**kw):
        await client.send_json_auto_id({"type": "nebula/alerts", **kw})
        return await client.receive_json()

    before = _reload_key(entry)
    r = (await ask())["result"]
    assert r["critical"] is True and [(p["name"], p["on"]) for p in r["phones"]] == [("iPhone", True), ("Pixel 8", False)]
    r = (await ask(phones=["mobile_app_pixel_8"], critical=False))["result"]
    assert [p["on"] for p in r["phones"]] == [False, True] and r["critical"] is False
    assert _reload_key(entry) == before  # so the panel and apps stay connected
    assert not (await ask(phones=["mobile_app_echo_show_5"]))["success"]
    assert not (await ask(test="notify_everyone"))["success"]
    await ask(test="mobile_app_pixel_8")
    assert [c.data["title"] for c in calls["mobile_app_pixel_8"]] == ["Nebula test alert"]
    assert calls["mobile_app_pixel_8"][0].data["data"]["push"] == {"interruption-level": "time-sensitive"}
    assert not calls["mobile_app_iphone"]


async def test_settings_page(hass, home):
    entry, *_ = home
    flow = NebulaOptionsFlow()
    flow.hass, flow.handler, flow._opts = hass, entry.entry_id, dict(entry.options)
    form = await flow.async_step_ring_alerts()
    phones, _critical = form["data_schema"].schema.items()
    assert [o["label"] for o in phones[1].config["options"]] == ["iPhone · iPhone17,1", "Pixel 8 · Pixel 8"]
    done = await flow.async_step_ring_alerts({"ring_notify_targets": ["mobile_app_pixel_8"], "ring_critical": False})
    assert done["data"] == {"ring_notify_targets": ["mobile_app_pixel_8"], "ring_critical": False}
