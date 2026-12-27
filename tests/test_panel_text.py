"""PanelChannel.run_text round trip, no Home Assistant needed — run: python3 tests/test_panel_text.py"""
import asyncio, importlib.util, pathlib, sys, types

for name, attrs in {
    "aiohttp": {"WSMsgType": object, "web": types.SimpleNamespace(WebSocketResponse=object, Request=object)},
    "homeassistant": {}, "homeassistant.components": {},
    "homeassistant.components.http": {"HomeAssistantView": object},
    "homeassistant.core": {"HomeAssistant": object, "callback": lambda f: f},
}.items():
    sys.modules[name] = m = types.ModuleType(name)
    vars(m).update(attrs)
path = pathlib.Path(__file__).resolve().parents[1] / "custom_components/nebula/panel.py"
sys.modules["nebula"] = pkg = types.ModuleType("nebula")
pkg.__path__ = [str(path.parent)]
spec = importlib.util.spec_from_file_location("nebula.panel", path)
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)


class Ws:
    closed = False

    def __init__(self, ch, reply):
        self.ch, self.reply = ch, reply

    async def send_json(self, m):
        assert m["action"] == "voice_text", m
        if self.reply != "silent":
            self.ch._on_message({"type": "voice_reply", "id": m["id"] + 99, "reply": "someone else's"})
            self.ch._on_message({"type": "voice_reply", "id": m["id"], "reply": self.reply})


async def main():
    ch = panel.PanelChannel("t")
    try:
        await ch.run_text("use bluetooth")
        raise AssertionError("offline panel answered")
    except ConnectionError:
        pass
    ch._ws = Ws(ch, "Connecting to iPhone…")
    assert await ch.run_text("use bluetooth") == "Connecting to iPhone…"
    ch._ws = Ws(ch, None)
    assert await ch.run_text("bluetooth banana") is None
    panel._REPLY_TIMEOUT = 0.05
    ch._ws = Ws(ch, "silent")
    try:
        await ch.run_text("use bluetooth")
        raise AssertionError("silent panel answered")
    except TimeoutError:
        pass
    assert not ch._replies and ch.media == panel.empty_media()
    print("run_text ok")

asyncio.run(main())
