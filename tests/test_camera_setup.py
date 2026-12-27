"""Camera setup and camera alerts, with the whole integration running and made-up Ring, Nest, Vivint and Reolink cameras.

Run: python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_camera_setup.py
"""
import sys
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nebula import camera_setup, cameras, setup_check

DOMAIN = "nebula"


@pytest.fixture
async def nebula(hass, enable_custom_integrations, mock_async_zeroconf):
    for name in ("homeassistant", "assist_pipeline"):
        assert await async_setup_component(hass, name, {})
    entry = MockConfigEntry(domain=DOMAIN, title="Nebula")
    entry.add_to_hass(hass)
    with patch("custom_components.nebula._async_register_sidebar_panel", AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    yield entry
    for e in hass.config_entries.async_entries():  # the made-up brands have nothing to unload
        if e.domain != DOMAIN:
            e.mock_state(hass, ConfigEntryState.NOT_LOADED)


def brand_entry(hass, domain, state=ConfigEntryState.LOADED):
    entry = MockConfigEntry(domain=domain, title=domain)
    entry.add_to_hass(hass)
    entry.mock_state(hass, state)
    return entry


def camera(hass, entry, key, features=2, maker="Maker"):
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(entry.domain, key)}, name=key.replace("_", " ").title(), manufacturer=maker)
    eid = extra(hass, entry, device, "camera", key)
    hass.states.async_set(eid, "idle", {"supported_features": features})
    return device, eid


def extra(hass, entry, device, domain, key, **kw):
    return er.async_get(hass).async_get_or_create(
        domain, entry.domain, f"{key}-{domain}", device_id=device.id, config_entry=entry, suggested_object_id=key, **kw).entity_id


async def ask(hass, hass_ws_client, **save):
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "nebula/camera_setup", **save})
    msg = await ws.receive_json()
    assert msg["success"], msg
    return msg["result"] | {"by": {b["id"]: b for b in msg["result"]["brands"]}}


def flows(hass, by_domain):
    """Forms Home Assistant has open, by brand: {"ring": "dhcp"}."""
    return patch.object(hass.config_entries.flow, "async_progress_by_handler",
                        lambda d, *a, **k: [{"context": {"source": by_domain[d]}}] if d in by_domain else [])


async def test_every_starting_point(hass, nebula, hass_ws_client):
    with flows(hass, {}):
        r = await ask(hass, hass_ws_client)
    assert [b["id"] for b in r["brands"] if b["star"]] == ["ring", "nest", "vivint"]
    assert {b["state"] for b in r["brands"]} == {"none"} and r["cameras"] == []

    with flows(hass, {"ring": "dhcp", "nest": "user"}):  # noticed on the network / the owner is typing in the form
        r = await ask(hass, hass_ws_client)
    assert r["by"]["ring"]["state"] == "found" and r["by"]["nest"]["state"] == "none"
    assert r["by"]["ring"]["steps"][-1]["url"] == "/config/integrations/dashboard"

    ring = brand_entry(hass, "ring")
    assert (await ask(hass, hass_ws_client))["by"]["ring"] | {"video": 0, "state": "connected"} == (await ask(hass, hass_ws_client))["by"]["ring"]
    camera(hass, ring, "front_door")
    assert (await ask(hass, hass_ws_client))["by"]["ring"]["video"] == 1
    with flows(hass, {"ring": "reauth"}):
        assert (await ask(hass, hass_ws_client))["by"]["ring"]["state"] == "signin"
    ring.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    assert (await ask(hass, hass_ws_client))["by"]["ring"]["state"] == "failed"
    ring.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    assert (await ask(hass, hass_ws_client))["by"]["ring"]["state"] == "starting"


async def test_other_brands_and_no_live_video(hass, nebula, hass_ws_client):
    camera(hass, brand_entry(hass, "blink"), "patio", features=0)  # pictures only
    r = await ask(hass, hass_ws_client)
    assert r["cameras"] == [] and r["by"]["other"]["state"] == "none"
    camera(hass, brand_entry(hass, "onvif"), "shed", maker="Acme Inc.")
    r = await ask(hass, hass_ws_client)
    assert r["by"]["other"]["video"] == 1 and (r["cameras"][0]["brand"], r["cameras"][0]["maker"]) == ("other", "Acme")


async def test_vivint_needs_its_add_on_and_a_new_home_assistant(hass, nebula, hass_ws_client):
    with patch.object(camera_setup, "HA_VERSION", "2026.10.4"):
        assert "2026.12 or newer. You have 2026.10.4" in (await ask(hass, hass_ws_client))["by"]["vivint"]["problem"]
    for version in ("2026.12.0", "2027.1.0"):
        with patch.object(camera_setup, "HA_VERSION", version):
            v = (await ask(hass, hass_ws_client))["by"]["vivint"]
        assert v["problem"] == "" and v["installed"] is False


async def test_choosing(hass, nebula, hass_ws_client):
    ring = brand_entry(hass, "ring")
    _, a = camera(hass, ring, "front_door")
    _, b = camera(hass, ring, "garage")
    line = lambda: setup_check.checklist(hass, nebula)[-1]  # noqa: E731
    assert line()["state"] == "todo" and line()["detail"].startswith("2 found") and not line()["required"]
    hass.config_entries.async_update_entry(nebula, options={"cameras": ["camera.unplugged"], "ring_critical": True})
    before = hass.data[DOMAIN][nebula.entry_id]
    r = await ask(hass, hass_ws_client, cameras=[a, "camera.made_up"])
    assert nebula.options["cameras"] == ["camera.unplugged", a] and nebula.options["ring_critical"] is True
    assert {c["id"]: c["chosen"] for c in r["cameras"]} == {a: True, b: False}
    assert hass.data[DOMAIN][nebula.entry_id] is before  # panels and apps stay connected
    assert line()["state"] == "ok"
    with flows(hass, {"ring": "reauth"}):
        assert line()["state"] == "attention"
    assert (await ask(hass, hass_ws_client, none=True))["none"] and nebula.options["cameras"] == []
    assert (line()["state"], line()["detail"]) == ("ok", "You're not using cameras")
    assert (await ask(hass, hass_ws_client, cameras=[b]))["none"] is False


async def test_only_an_admin_may_choose(hass, nebula, hass_ws_client, hass_read_only_access_token):
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json({"id": 1, "type": "nebula/camera_setup", "none": True})
    assert (await ws.receive_json())["error"]["code"] == "unauthorized" and "no_cameras" not in nebula.options


@pytest.fixture
async def alerts(hass, nebula):
    from homeassistant.helpers.dispatcher import async_dispatcher_connect
    got = []
    async_dispatcher_connect(hass, cameras.SIGNAL, lambda m: m["type"] == "alert" and got.append(m))

    async def fire(eid, state, **attrs):
        hass.states.async_set(eid, state, attrs)
        await hass.async_block_till_done()
        return [a["kind"] for a in got]

    fire.got = got
    return fire


def now():
    return datetime.now(timezone.utc).isoformat()


async def test_vivint_motion_shows_once(hass, nebula, alerts):
    v = brand_entry(hass, "vivint")
    device, cam = camera(hass, v, "driveway")
    hass.config_entries.async_update_entry(nebula, options={"cameras": [cam]})
    ev = extra(hass, v, device, "event", "driveway_motion")
    sensor = extra(hass, v, device, "binary_sensor", "driveway_motion")
    await alerts(sensor, "off", device_class="motion")
    await alerts(ev, now(), device_class="motion", event_type="motion")
    assert await alerts(sensor, "on", device_class="motion") == ["motion"]
    bell = extra(hass, v, device, "event", "driveway_bell")
    assert await alerts(bell, now(), device_class="doorbell", event_type="ring") == ["motion", "doorbell"]  # never held back


async def test_nest_says_what_it_saw_and_reolink_doorbell_rings(hass, nebula, alerts):
    n, r = brand_entry(hass, "nest"), brand_entry(hass, "reolink")
    d1, c1 = camera(hass, n, "porch")
    d2, c2 = camera(hass, r, "gate")
    press = extra(hass, r, d2, "binary_sensor", "gate_visitor", translation_key="visitor")
    hass.config_entries.async_update_entry(nebula, options={"cameras": [c1, c2]})
    assert await alerts(extra(hass, n, d1, "event", "porch_motion"), now(), device_class="motion", event_type="camera_person") == ["person"]
    await alerts(press, "off")
    assert await alerts(press, "on") == ["person", "doorbell"] and alerts.got[-1]["name"] == "Gate"
    assert next(c for c in cameras.chosen(hass) if c["id"] == c2)["doorbell"]


async def test_ring_motion_heard_about_late(hass, nebula, alerts):
    ring = brand_entry(hass, "ring")
    device, cam = camera(hass, ring, "backyard")
    hass.config_entries.async_update_entry(nebula, options={"cameras": [cam]})
    seen = extra(hass, ring, device, "sensor", "backyard_last", translation_key="last_activity")
    iso = lambda ago: datetime.fromtimestamp(time.time() - ago, timezone.utc).isoformat()  # noqa: E731
    assert await alerts(seen, iso(600), category="motion") == []  # old news, as after a restart
    assert await alerts(seen, iso(5), category="on_demand") == []  # somebody watched live
    assert await alerts(seen, iso(40), category="motion") == ["motion"]
    assert alerts.got[0]["late"] is True and 35 < time.time() - alerts.got[0]["at"] < 50
    assert await alerts(seen, iso(3), category="ding") == ["motion"]  # too late to run to the door
    live = extra(hass, ring, device, "event", "backyard_motion")
    assert await alerts(live, now(), device_class="motion", event_type="motion") == ["motion"]  # the same motion, instantly


async def test_picture_says_when_it_is_old(hass, nebula, hass_client):
    _, old = camera(hass, brand_entry(hass, "ring"), "front_door")
    _, new = camera(hass, brand_entry(hass, "vivint"), "driveway")
    hass.config_entries.async_update_entry(nebula, options={"cameras": [old, new]})
    client = await hass_client()
    sys.modules.setdefault("turbojpeg", MagicMock())  # only resizes pictures; not installed here
    from homeassistant.components.camera import Image
    with patch("homeassistant.components.camera.async_get_image", AsyncMock(return_value=Image("image/jpeg", b"\xff\xd8x"))):
        got = {c: (await client.get(f"/api/nebula/camera_snapshot/{c}")).headers["X-Nebula-Fresh"] for c in (old, new)}
    assert got == {old: "0", new: "1"}


async def test_vivint_locks_doors_and_alarm_stay_out_until_turned_on(hass, nebula, hass_ws_client):
    """Voice, the device list the apps get, and commands from the apps. Other brands' locks work as before."""
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity, async_should_expose
    from homeassistant.helpers import area_registry as ar

    room = ar.async_get(hass).async_create("Hall").id
    v, other = brand_entry(hass, "vivint"), brand_entry(hass, "august")
    v_dev, _ = camera(hass, v, "driveway")
    o_dev, _ = camera(hass, other, "side")
    for d in (v_dev, o_dev):
        dr.async_get(hass).async_update_device(d.id, area_id=room)
    lock, door, alarm = (extra(hass, v, v_dev, d, "front") for d in ("lock", "cover", "alarm_control_panel"))
    lamp, theirs = extra(hass, v, v_dev, "light", "hall"), extra(hass, other, o_dev, "lock", "back")
    await hass.async_block_till_done()
    for eid in (lock, door, alarm, lamp, theirs):
        hass.states.async_set(eid, "off")
    voice = lambda eid: async_should_expose(hass, "conversation", eid)  # noqa: E731
    assert [voice(e) for e in (lock, door, alarm, lamp)] == [False, False, False, True]

    calls = []
    for domain in ("lock", "cover", "homeassistant"):
        for service in ("unlock", "open_cover", "toggle"):
            hass.services.async_register(domain, service, lambda c: calls.append(c.data["entity_id"]))
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "nebula/subscribe"})
    while (snap := (await ws.receive_json()).get("event") or {}).get("type") != "snapshot":
        pass
    shown = {e["entity_id"] for r in snap["rooms"] for e in r["entities"]}
    assert {lamp, theirs} <= shown and not shown & {lock, door, alarm}

    n = 1

    async def call(domain, service, **kw):
        nonlocal n
        n += 1
        await ws.send_json({"id": n, "type": "nebula/call", "domain": domain, "service": service, **kw})
        while (msg := await ws.receive_json())["id"] != n:
            pass
        await hass.async_block_till_done()
        return msg["success"]

    assert not await call("lock", "unlock", target={"entity_id": lock})
    assert not await call("homeassistant", "toggle", target={"entity_id": [lamp, lock]})
    assert not await call("cover", "open_cover", data={"entity_id": door.upper()})
    assert not await call("lock", "unlock", target={"entity_id": f"{theirs}, {lock}"})
    assert not await call("lock", "unlock", target={"entity_id": "all"})
    assert calls == []
    assert await call("lock", "unlock", target={"entity_id": theirs}) and calls == [theirs]

    async_expose_entity(hass, "conversation", lock, True)  # the owner turns it on
    await hass.async_block_till_done()
    assert await call("lock", "unlock", target={"entity_id": lock}) and calls[-1] == lock
    assert not await call("cover", "open_cover", target={"entity_id": door})  # only the one they chose
