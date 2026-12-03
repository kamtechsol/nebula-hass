"""What the local agent has learned from Nebula Assist (Gemini).

Every general-knowledge answer Nebula Assist gives is remembered here (HA's
own storage, `.storage/nebula.learned`), so when Gemini is unreachable or
slow the local agent can still answer a question it has heard before.
Answers that go stale (anything about today, the news, prices, the weather)
or are about the household itself are never learned.
"""

from __future__ import annotations

from difflib import get_close_matches
import re
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

_KEY = "nebula.learned"
_MAX = 2000  # oldest answers are dropped past this
_VOLATILE = re.compile(
    r"\b(today|tonight|tomorrow|yesterday|now|current(ly)?|latest|recent(ly)?|"
    r"this (week|month|year|weekend)|next|news|score|scores|price|stock|weather|"
    r"forecast|time|date|my|our|me|i|we)\b",
    re.IGNORECASE,
)
_LEAD = re.compile(r"^(hey |ok |okay )?(nebula )?(please )?(can you |could you )?(tell me )?")


def normalize(question: str) -> str:
    q = re.sub(r"[^\w\s']", " ", question.lower())
    q = re.sub(r"\s+", " ", q).strip()
    return _LEAD.sub("", q).strip()


class LearnedKnowledge:
    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict] = Store(hass, 1, _KEY)
        self._data: dict[str, dict] = {}

    async def async_load(self) -> None:
        self._data = await self._store.async_load() or {}

    def lookup(self, question: str) -> str | None:
        q = normalize(question)
        hit = self._data.get(q)
        if hit is None:
            close = get_close_matches(q, self._data.keys(), n=1, cutoff=0.9)
            hit = self._data[close[0]] if close else None
        return hit["a"] if hit else None

    def learn(self, question: str, answer: str) -> bool:
        q = normalize(question)
        if not q or not answer.strip() or _VOLATILE.search(q):
            return False
        self._data[q] = {"a": answer.strip(), "t": int(time.time())}
        if len(self._data) > _MAX:
            del self._data[min(self._data, key=lambda k: self._data[k]["t"])]
        self._store.async_delay_save(lambda: self._data, 10)
        return True
