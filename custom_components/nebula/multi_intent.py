"""Split a sentence naming several smart-home commands into its clauses.

"Turn on the lights and play some jazz" names two commands; HA's built-in
agent only matches one sentence template per turn. conversation.py runs each
clause from here back through that built-in agent.

The split is local (regex), never an LLM: smart-home changes only ever go
through the built-in agent, and the split decides what gets executed. A split
only counts when EVERY clause starts like a command, so "turn on the kitchen
and dining room lights" is never half-run as "turn on the kitchen".
"""

from __future__ import annotations

import re

# Command-shaped text: starts with a smart-home verb.
COMMAND = re.compile(
    r"^\s*(please\s+)?(turn|switch|set|make|dim|brighten|open|close|lock|unlock|"
    r"start|stop|pause|resume|play|skip|raise|lower|increase|decrease|"
    r"activate|run|arm|disarm|put|change|cancel|add)\b",
    re.IGNORECASE,
)
_SEP = re.compile(r"\s*,\s*(?:and\s+|then\s+)?|\s+and\s+then\s+|\s+then\s+|\s+and\s+", re.IGNORECASE)


def split_compound_command(text: str) -> list[str]:
    """Each command clause, or [] when `text` isn't 2+ commands."""
    parts = [p.strip(" .!?") for p in _SEP.split(text)]
    parts = [p for p in parts if p]
    if len(parts) < 2 or not all(COMMAND.match(p) for p in parts):
        return []
    return parts


if __name__ == "__main__":
    assert split_compound_command("turn on the lights and play some jazz") == [
        "turn on the lights", "play some jazz"]
    assert split_compound_command("Turn off the fan, then lock the front door.") == [
        "Turn off the fan", "lock the front door"]
    assert split_compound_command("turn on the kitchen and dining room lights") == []
    assert split_compound_command("who is tom and jerry") == []
    print("ok")
