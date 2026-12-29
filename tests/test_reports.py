"""Reports from a panel, with the whole integration running.

Run: python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_reports.py
"""
import base64
import re
import pathlib
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nebula import reports
from custom_components.nebula.const import CONF_PANEL_TOKEN, DOMAIN

JPEG = b"\xff\xd8\xff\xe0 a picture \xff\xd9"
CRASH = {"type": "report", "kind": "closed", "at": 1_798_500_000_000, "error": "java.lang.IllegalStateException", "steps": "02:01  Home screen\n02:02  Next", "serial": "X1"}


@pytest.fixture
async def panel(hass, enable_custom_integrations, mock_async_zeroconf, hass_client_no_auth, tmp_path):
    hass.config.config_dir = str(tmp_path)  # pictures are real files
    for name in ("homeassistant", "assist_pipeline"):
        assert await async_setup_component(hass, name, {})
    entry = MockConfigEntry(domain=DOMAIN, title="Nebula", options={CONF_PANEL_TOKEN: "sample"})
    entry.add_to_hass(hass)
    with patch("custom_components.nebula._async_register_sidebar_panel", AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    client = await hass_client_no_auth()
    ws = await client.ws_connect("/api/nebula/panel?token=sample")
    assert (await ws.receive_json())["reports"] is True  # the panel waits for this before it sends any
    yield ws
    await ws.close()


async def ask(ws, kind="nebula/reports", **more):
    await ws.send_json_auto_id({"type": kind, **more})
    return await ws.receive_json()


async def test_sent_kept_read_deleted(hass, panel, hass_ws_client, hass_client, tmp_path):
    ws = await hass_ws_client(hass)
    bug = {**CRASH, "kind": "bug", "at": CRASH["at"] + 5, "text": "<b>It stopped</b>\x07", "song": "must not arrive", "picture": base64.b64encode(JPEG).decode()}
    for msg in (CRASH, bug, bug):  # the last one again, as if the answer got lost
        await panel.send_json(msg)
        assert await panel.receive_json() == {"type": "report_ok", "at": msg["at"]}
    got = (await ask(ws))["result"]["reports"]
    assert [r["kind"] for r in got] == ["bug", "closed"]
    assert got[0]["text"] == "<b>It stopped</b>" and "song" not in got[0] and got[0]["picture"] is True
    assert got[1]["steps"] == CRASH["steps"] and got[1]["picture"] is False
    http = await hass_client()
    res = await http.get(f"/api/nebula/report_picture/{got[0]['id']}")
    assert (res.status, await res.read(), res.content_type) == (200, JPEG, "image/jpeg")
    assert (await http.get(f"/api/nebula/report_picture/{got[1]['id']}")).status == 404
    for made_up in ("nebula.reports", "..%2Fnebula.reports"):
        assert (await http.get(f"/api/nebula/report_picture/{made_up}")).status in (400, 404)
    left = (await ask(ws, "nebula/reports/delete", report=got[0]["id"]))["result"]["reports"]
    assert [r["kind"] for r in left] == ["closed"]
    assert not list(tmp_path.rglob("*.jpg"))


async def test_only_admins(hass, panel, hass_ws_client, hass_client, hass_client_no_auth, hass_read_only_access_token):
    app = await hass_ws_client(hass)  # a phone that follows the panel hears nothing of it
    await app.send_json_auto_id({"type": "nebula/subscribe", "client": "app", "name": "Phone"})
    assert (await app.receive_json())["type"] in ("event", "result")
    await panel.send_json({**CRASH, "picture": base64.b64encode(JPEG).decode()})
    assert (await panel.receive_json())["type"] == "report_ok"
    with pytest.raises(TimeoutError):
        while True:
            assert "report" not in str(await app.receive_json(timeout=0.5))
    other = await hass_ws_client(hass, hass_read_only_access_token)
    for kind, more in (("nebula/reports", {}), ("nebula/reports/delete", {"report": "x"})):
        assert (await ask(other, kind, **more))["error"]["code"] == "unauthorized"
    rid = (await ask(await hass_ws_client(hass)))["result"]["reports"][0]["id"]
    url = f"/api/nebula/report_picture/{rid}"
    assert (await (await hass_client(hass_read_only_access_token)).get(url)).status == 403
    assert (await (await hass_client_no_auth()).get(url)).status == 401


async def test_not_a_report(hass, panel, hass_ws_client):
    for bad in ({}, {"kind": "closed"}, {"kind": "virus", "at": 5}, {"kind": "bug", "at": "5"}, {"kind": "bug", "at": True}, {"kind": "bug", "at": -1}):
        assert reports.clean(bad) is None
        await panel.send_json({"type": "report", **bad})
    await panel.send_json(CRASH)  # only this one is answered, and the link still works
    assert (await panel.receive_json())["at"] == CRASH["at"]
    for pic in ("%%%", base64.b64encode(b"<html>").decode(), "A" * 2_000_000, 7, None):
        assert reports.clean({**CRASH, "picture": pic})[1] is None
    assert len(reports.clean({**CRASH, "text": "a" * 9_000})[0]["text"]) == reports.MAX_TEXT


async def test_keeps_the_newest_fifty(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    store = reports.ReportStore(hass)
    for n in range(1, 54):
        await store.add(*reports.clean({**CRASH, "at": n, "picture": base64.b64encode(JPEG).decode()}))
    assert [r["at"] for r in await store.all()] == list(range(53, 3, -1))
    assert len(list(tmp_path.rglob("*.jpg"))) == 50
    assert await reports.ReportStore(hass).picture((await store.all())[0]["id"]) == JPEG  # and after a restart


def test_every_button_on_the_page_is_heard():
    js = (pathlib.Path(reports.__file__).parent / "panel_frontend/nebula-panel.js").read_text()
    body = js[js.index("  _onClick(e) {"):]; body = body[:body.index("\n  }\n")]
    listed = set(re.findall(r"\[data-([a-z-]+)\]", body.split("\n")[1]))
    used = {re.sub("([A-Z])", lambda m: "-" + m[1].lower(), k) for k in re.findall(r"\bif \(d\.(\w+)\)", body)}
    assert used and not used - listed, used - listed
