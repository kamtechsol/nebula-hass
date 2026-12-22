"""Checks _KNOWLEDGE with HA's own sentence matcher — run: uv run --with hassil --with pyyaml python tests/test_knowledge.py"""
import ast, pathlib, re, sys
import yaml
from hassil import Intents, recognize_best

root = pathlib.Path(__file__).resolve().parents[1] / "custom_components/nebula"


def load(name, *wanted):
    """Named top-level definitions of a module, without importing Home Assistant."""
    tree = ast.parse((root / name).read_text())
    ns = {"re": re}
    for n in tree.body:
        target = getattr(n, "target", None) or (n.targets[0] if isinstance(n, ast.Assign) else None)
        if (getattr(target, "id", None) or getattr(n, "name", None)) in wanted:
            exec(compile(ast.Module([n], []), name, "exec"), ns)
    return ns


kb = load("knowledge_intent.py", "INTENT_KNOWLEDGE", "_KNOWLEDGE", "_build_sentences_yaml")
conv = load("conversation.py", "_NO_MATCH_SPEECH", "_WEATHER", "_PLAY_QUERY")
panel = load("router.py", "_PANEL", "_PHONE")
merged = yaml.safe_load(kb["_build_sentences_yaml"]())
for f in ("help_intent.py", "game_intent.py"):
    merged["intents"].update(yaml.safe_load(load(f, "_SENTENCES_YAML")["_SENTENCES_YAML"])["intents"])
intents = Intents.from_dict(merged)

ids = [e["id"] for e in kb["_KNOWLEDGE"]]
asked = [q for e in kb["_KNOWLEDGE"] for q in e["questions"]]
assert len(ids) == len(set(ids)), "duplicate topic"
assert len(asked) == len(set(asked)), sorted({q for q in asked if asked.count(q) > 1})
for e in kb["_KNOWLEDGE"]:
    assert not conv["_NO_MATCH_SPEECH"].search(e["answer"]), e["id"]  # would be thrown away as a miss
    for q in e["questions"]:
        assert not (panel["_PANEL"].search(q) or panel["_PHONE"].search(q) or conv["_WEATHER"].search(q)), q
        for said in (q, q.capitalize() + "?", q.capitalize() + "."):
            hit = recognize_best(said, intents)
            assert hit and hit.intent.name == "NebulaKnowledge", said
            assert hit.entities["topic"].value == e["id"], (said, hit.entities)
for other in ("hello", "who are you", "what can you do", "good morning to my mom", "what song is this", "play thank you by dido"):
    hit = recognize_best(other, intents)
    assert not hit or hit.intent.name != "NebulaKnowledge", other
print(f"{len(ids)} topics, {len(asked)} phrasings ok")
