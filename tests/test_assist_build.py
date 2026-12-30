"""Nebula Assist can't change without a new build number.

python3 tests/test_assist_build.py raises the number if anything changed.
"""

import ast
import hashlib
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "nebula"
BUILD = ROOT / "assist_build.py"
PARTS = (
    "conversation",
    "forecast",
    "game_intent",
    "hearing",
    "help_intent",
    "knowledge_intent",
    "learned",
    "multi_intent",
    "places",
    "quick",
    "router",
    "search_intent",
)


def _code() -> str:
    """Fingerprint of everything that decides what Nebula Assist says and does."""
    digest = hashlib.sha256()
    for part in PARTS:
        digest.update((ROOT / f"{part}.py").read_bytes())
    for text in ("misheard.txt", "panel_commands.txt", "places.txt"):
        digest.update((ROOT / text).read_bytes())
    for node in ast.parse((ROOT / "const.py").read_text()).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "DEFAULT_PERSONA":
            digest.update(ast.literal_eval(node.value).encode())
            return digest.hexdigest()[:16]
    raise AssertionError("DEFAULT_PERSONA is gone from const.py")


def _saved() -> tuple[int, str]:
    text = BUILD.read_text()
    return (
        int(re.search(r"^ASSIST_BUILD = (\d+)$", text, re.M)[1]),
        re.search(r'^ASSIST_CODE = "(\w*)"$', text, re.M)[1],
    )


def test_new_code_has_a_new_number() -> None:
    assert _saved()[1] == _code(), "run python3 tests/test_assist_build.py"


if __name__ == "__main__":
    number, old = _saved()
    if old != _code():
        number += bool(old)  # the very first run only fills in the fingerprint
        text = re.sub(r"(?m)^ASSIST_BUILD = \d+$", f"ASSIST_BUILD = {number}", BUILD.read_text())
        BUILD.write_text(re.sub(r'(?m)^ASSIST_CODE = "\w*"$', f'ASSIST_CODE = "{_code()}"', text))
    print(f"Nebula Assist build {number}")
