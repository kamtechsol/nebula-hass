"""Wikipedia lookups for Nebula Assist's on-screen search card.

Nebula Assist (Gemini with Google Search) writes the answer. Alongside it,
this module looks the question's subject up on Wikipedia's free public API
(no key) for two things: the photo + source link on the answer screen, and
an offline answer — the article's opening sentences — when Gemini is
unreachable. Every function degrades to None on any failure.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import quote

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

_SEARCH_URL = "https://en.wikipedia.org/w/api.php"
_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
_REQUEST_TIMEOUT = 6
# Wikimedia rejects requests with no descriptive User-Agent (403) regardless
# of the Accept header — confirmed live against the real API.
_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "NebulaHomeAssistant/1.0 (https://github.com/kamtechsol/nebula-hass)",
}


async def async_find_subject(hass: HomeAssistant, query: str) -> dict[str, Any] | None:
    """The Wikipedia page summary for the query's subject, or None (no hit,
    a disambiguation page, or no extract)."""
    session = async_get_clientsession(hass)
    title = await _find_title(session, query)
    if not title:
        return None
    page = await _fetch_summary(session, title)
    if not page or page.get("type") == "disambiguation" or not page.get("extract"):
        return None
    return page


def page_matches(page: dict[str, Any], answer: str) -> bool:
    """Whether the AI's answer is about this page's subject — so the screen
    never shows a photo of something the answer doesn't mention."""
    title = re.sub(r"\s*\(.*?\)", "", page.get("title") or "").strip().lower()
    return bool(title) and title in answer.lower()


_ASKS_ABOUT = re.compile(
    r"^\W*(?:who|what)(?:'s|’s|\s+(?:is|are|was|were))\s+|^\W*(?:tell me about|define|describe|look up|search for)\s+",
    re.IGNORECASE,
)


def _subject(text: str) -> str:
    words = re.findall(r"\w+", text.lower())
    return " ".join(words[1:] if words[:1] in (["the"], ["a"], ["an"]) else words)


def answers(page: dict[str, Any], question: str) -> bool:
    """Whether the article's opening really answers the question, with nobody to check it: only "who / what is X" with an
    article called X. Anything else picked by search alone can be about something different ("what is the capital of
    Spain" finds an article on capital punishment)."""
    asked = _ASKS_ABOUT.sub("", question)
    title = re.sub(r"\s*\(.*?\)", "", page.get("title") or "")
    return asked != question and bool(title) and _subject(asked) == _subject(title)


def extract_answer(page: dict[str, Any]) -> str:
    """The article's first two sentences, as the offline spoken answer."""
    sentences = re.split(r"(?<=[.!?])\s+", (page.get("extract") or "").strip())
    return " ".join(sentences[:2])


def screen_for(query: str, description: str, page: dict[str, Any]) -> dict[str, Any]:
    """A `nebula_screen` search directive. `description` is exactly what gets
    spoken, so speech and screen never disagree."""
    content_urls = page.get("content_urls") or {}
    return {
        "v": 1,
        "type": "search",
        "query": query,
        "description": description,
        "results": [
            {
                "title": page.get("title"),
                "image_url": (page.get("thumbnail") or {}).get("source"),
                "source_url": (content_urls.get("desktop") or {}).get("page"),
            }
        ],
    }


async def _find_title(session, query: str) -> str | None:
    try:
        async with asyncio.timeout(_REQUEST_TIMEOUT):
            resp = await session.get(
                _SEARCH_URL,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": 1,
                    "format": "json",
                },
                headers=_HEADERS,
            )
            if resp.status != 200:
                _LOGGER.info("Nebula search: Wikipedia search HTTP %s", resp.status)
                return None
            data = await resp.json(content_type=None)
    except Exception:  # noqa: BLE001 - network/timeout/parse, always degrade gracefully
        _LOGGER.info("Nebula search: Wikipedia search failed", exc_info=True)
        return None
    hits = ((data.get("query") or {}).get("search")) or []
    return hits[0].get("title") if hits else None


async def _fetch_summary(session, title: str) -> dict[str, Any] | None:
    url = _SUMMARY_URL.format(title=quote(title.replace(" ", "_")))
    try:
        async with asyncio.timeout(_REQUEST_TIMEOUT):
            resp = await session.get(url, headers=_HEADERS)
            if resp.status != 200:
                _LOGGER.info("Nebula search: Wikipedia summary HTTP %s", resp.status)
                return None
            return await resp.json(content_type=None)
    except Exception:  # noqa: BLE001
        _LOGGER.info("Nebula search: Wikipedia summary failed", exc_info=True)
        return None
