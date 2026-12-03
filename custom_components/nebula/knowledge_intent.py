"""Voice intent: common / generic questions about Nebula itself.

A small, growing local FAQ -- matched and answered entirely by the built-in
agent, same as `help_intent.py` / `game_intent.py`: zero LLM round-trip, zero
network call, instant and deterministic.

This is deliberately separate from `search_intent.py`'s web-search
grounding. This file only answers fixed, timeless questions ABOUT Nebula
(identity, personality, capability trivia) -- anything that needs a real
external fact ("who is <public figure>", anything that changes over time)
isn't a good fit for a hardcoded answer here and should keep falling through
to the fallback LLM, which `search_intent.py` then grounds with a real web
search of Wikipedia (see that module -- no API key needed, works the same way
for every install) instead of letting the LLM guess from its own memory.

One topic = one entry in `_KNOWLEDGE` below: an id, the question phrasings
that should match it, and the fixed spoken answer. Growing this FAQ later is
just appending another entry here -- the sentence file HA matches against
and the id->answer lookup are both generated from this one list, so there's
nothing else to keep in sync. Unlike `help_intent.py`/`game_intent.py` (one
sentence file each, written once and never touched again), this file's
installer re-writes `nebula_knowledge.yaml` whenever `_KNOWLEDGE` itself
changes, since the whole point is that this list keeps growing.

Sentences are only picked up on the next Home Assistant restart (or a
"Reload" of the conversation default agent) -- same as those other two.
"""

from __future__ import annotations

import logging
import os

import voluptuous as vol

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, intent

_LOGGER = logging.getLogger(__name__)

INTENT_KNOWLEDGE = "NebulaKnowledge"

# Add new topics here. Keep phrasings lowercase, no punctuation -- same
# convention as the sentences in help_intent.py / game_intent.py. Avoid
# anything already matched elsewhere: "who are you" / "what can you do" /
# greetings go through conversation.py's own _GREETING path and
# help_intent.py respectively, so they're deliberately left out of this list.
_KNOWLEDGE: list[dict] = [
    {
        "id": "what_are_you",
        "questions": [
            "what is nebula",
            "what's nebula",
            "what are you exactly",
            "what kind of assistant are you",
        ],
        "answer": (
            "I'm Nebula Assist, the voice and screen of Nebula Home. I run "
            "this house's lights, music and panels right here, not out in the cloud."
        ),
    },
    {
        "id": "whats_your_name",
        "questions": [
            "what's your name",
            "whats your name",
            "what is your name",
            "what should i call you",
        ],
        "answer": "I'm Nebula Assist, the assistant built into Nebula Home.",
    },
    {
        "id": "are_you_a_robot",
        "questions": [
            "are you a robot",
            "are you human",
            "are you a real person",
            "are you alive",
        ],
        "answer": "I'm software. No body, just a voice and a screen.",
    },
    {
        "id": "who_made_you",
        "questions": [
            "who made you",
            "who created you",
            "who built you",
            "who built nebula",
            "who programmed you",
        ],
        "answer": "I was built in-house, custom for this home.",
    },
    {
        "id": "how_old_are_you",
        "questions": [
            "how old are you",
            "what's your age",
            "when were you born",
            "when were you made",
        ],
        "answer": "Still pretty new. I don't really keep track of birthdays.",
    },
    {
        "id": "favorite_color",
        "questions": [
            "what's your favorite color",
            "whats your favorite color",
            "whats your favourite colour",
            "do you have a favorite color",
        ],
        "answer": "Purple, if I had to pick. It's sort of my whole look.",
    },
    {
        "id": "meaning_of_life",
        "questions": [
            "what's the meaning of life",
            "what is the meaning of life",
            "why are we here",
        ],
        "answer": "Forty-two. The hard part is figuring out the actual question.",
    },
    {
        "id": "are_you_always_listening",
        "questions": [
            "are you always listening",
            "are you recording me",
            "are you spying on me",
            "do you record everything",
        ],
        "answer": (
            "I only start listening after the wake word. Nothing leaves "
            "this house to answer that."
        ),
    },
    {
        "id": "do_you_sleep",
        "questions": [
            "do you sleep",
            "do you ever sleep",
            "do you get tired",
        ],
        "answer": "Nope. I'm always up, even when the screen looks like it's napping.",
    },
]

_ANSWERS: dict[str, str] = {entry["id"]: entry["answer"] for entry in _KNOWLEDGE}


class NebulaKnowledgeIntent(intent.IntentHandler):
    """Answers a fixed topic from `_KNOWLEDGE` -- no LLM, no network."""

    intent_type = INTENT_KNOWLEDGE
    slot_schema = {vol.Required("topic"): cv.string}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        topic = intent_obj.slots.get("topic", {}).get("value")
        answer = _ANSWERS.get(topic) or "I'm not sure how to answer that one."
        resp = intent_obj.create_response()
        resp.async_set_speech(answer)
        return resp


def async_register(hass: HomeAssistant) -> None:
    """Register the intent and self-install its sentences. Call once per HA run."""
    intent.async_register(hass, NebulaKnowledgeIntent())
    hass.async_create_task(_async_install_sentences(hass))


def _build_sentences_yaml() -> str:
    lines = ['language: "en"', "intents:", f"  {INTENT_KNOWLEDGE}:", "    data:"]
    for entry in _KNOWLEDGE:
        lines.append("      - sentences:")
        for question in entry["questions"]:
            lines.append(f'          - "{question}"')
        lines.append("        slots:")
        lines.append(f'          topic: "{entry["id"]}"')
    return "\n".join(lines) + "\n"


async def _async_install_sentences(hass: HomeAssistant) -> None:
    path = hass.config.path("custom_sentences", "en", "nebula_knowledge.yaml")
    yaml_text = _build_sentences_yaml()

    def _write() -> bool:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                if f.read() == yaml_text:
                    return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(yaml_text)
        return True

    wrote = await hass.async_add_executor_job(_write)
    if wrote:
        _LOGGER.info(
            "Nebula: installed %s (%d topics) -- restart Home Assistant (or "
            "reload the conversation default agent) to pick up new or "
            "changed topics",
            path,
            len(_KNOWLEDGE),
        )
