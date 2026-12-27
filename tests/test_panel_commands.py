"""The on-device command list. python3 tests/test_panel_commands.py [path of the panel's copy]"""

import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "nebula"
spec = importlib.util.spec_from_file_location("router", ROOT / "router.py")
router = importlib.util.module_from_spec(spec)
sys.modules["router"] = router
spec.loader.exec_module(router)

CAMS = [{"name": "Front Door", "doorbell": True}]


def _taken(text: str) -> list[str]:
    t = text.lower()
    return [c.id for c in router.PANEL_COMMANDS if (c.match and c.match.search(t)) or (c.here and c.here.search(t))]


def test_every_example_finds_its_own_command_only() -> None:
    for c in router.PANEL_COMMANDS:
        for t in c.examples("say"):
            assert _taken(t) == ([] if "code" in c.fields else [c.id]), (c.id, t, _taken(t))
        for t in c.examples("not"):
            assert c.id not in _taken(t), (c.id, t)


def test_phone_commands_go_to_the_panel() -> None:
    for c in router.PANEL_COMMANDS:
        for t in c.examples("say"):
            if c.here and c.here.search(t.lower()):
                assert not router.is_panel_command(t), t
            elif c.phone and c.id != "whats_playing":  # Home Assistant's own players may be what's meant
                assert router.is_panel_command(t) or router.is_camera_command(t, CAMS), (c.id, t)
            elif "code" not in c.fields and not c.phone:
                assert not router.is_panel_command(t), (c.id, t)


def test_entries_are_complete() -> None:
    ids = [c.id for c in router.PANEL_COMMANDS]
    assert len(ids) == len(set(ids)) > 50
    for c in router.PANEL_COMMANDS:
        assert {"group", "what", "say", "reply", "voice", "phone"} <= set(c.fields), c.id
        assert bool(c.match) != ("code" in c.fields), c.id
        assert c.fields["voice"] in ("spoken", "chime") and c.fields["phone"] in ("yes", "no"), c.id


if __name__ == "__main__":
    test_entries_are_complete()
    test_every_example_finds_its_own_command_only()
    test_phone_commands_go_to_the_panel()
    if len(sys.argv) > 1:
        assert pathlib.Path(sys.argv[1]).read_bytes() == (ROOT / "panel_commands.txt").read_bytes(), "the two copies differ"
    print(f"{len(router.PANEL_COMMANDS)} commands, {sum(len(c.examples('say')) for c in router.PANEL_COMMANDS)} examples ok")
