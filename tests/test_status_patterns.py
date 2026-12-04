"""Phrasings status.py must (and must not) claim — run: python3 tests/test_status_patterns.py
(status.py imports Home Assistant, so only its regexes are loaded here.)"""

import ast
import pathlib
import re

src = (pathlib.Path(__file__).resolve().parents[1] / "custom_components/nebula/status.py").read_text()
ns = {"re": re}
for n in ast.parse(src).body:
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("SERVER_Q", "_STATUS_Q", "_WHATS_ON"):
        ns[n.targets[0].id] = eval(compile(ast.Expression(n.value), "status", "eval"), ns)
S, Q, W = ns["SERVER_Q"], ns["_STATUS_Q"], ns["_WHATS_ON"]

for t in ["home assistant status", "is the server up", "how's the hub doing", "is home assistant running",
          "what's the system status", "home assistant version"]:
    assert S.search(t), t
for t in ["how is kevin hart", "what's the capital of france", "is it gonna rain"]:
    assert not S.search(t), t
for t, want in [("what's the status of the box fan", "the box fan"), ("status of front porch", "front porch"),
                ("how's the living room", "the living room"), ("is the strip light on", "the strip light"),
                ("what's the thermostat set to", "the thermostat"), ("is the front door locked", "the front door")]:
    m = Q.match(t)
    assert m and next(g for g in m.group("a", "b", "c", "d", "e") if g) == want, t
for t, area in [("what's on in the kitchen", "the kitchen"), ("which lights are on", None), ("is anything on", None),
                ("what's still on", None), ("are any lights on in the bedroom", "the bedroom")]:
    m = W.match(t)
    assert m and m.group("area") == area, t
assert not W.match("what's on tv tonight")
print("status patterns ok")
