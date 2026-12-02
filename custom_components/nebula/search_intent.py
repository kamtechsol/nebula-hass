"""Grounded general-knowledge answers for Nebula Assist's on-screen search card.

For a general-knowledge question that falls all the way through to the LLM
fallback agent ("who is X", "what is X"), this module looks the subject up
on Wikipedia's free public API, then asks the fallback agent to write ONE
short natural-language summary from that real article. That summary is used
as *both* the spoken reply and the on-screen description — never two
independently-generated answers that could disagree with each other.

Wikipedia's search + summary endpoints need no API key and no signup, so
this is always on for every install — unlike the Brave Search-based version
this replaced, which needed a self-hoster to sign up for a third API key on
top of the ones Spotify linking and the LLM fallback already require.

Returns `None` on any failure (no search hit, a disambiguation page, the
summary API erroring, or the fallback agent failing to write a summary) so
the caller falls back to a normal free-form LLM answer — exactly like before
this module existed.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import quote

from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import intent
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


async def async_build_search_screen(
    hass: HomeAssistant,
    query: str,
    agent_id: str,
    persona: str,
) -> dict[str, Any] | None:
    """Build a `nebula_screen` search directive, or None to fall back to a
    plain free-form LLM answer (no match, disambiguation page, or the
    summary agent call failing)."""
    session = async_get_clientsession(hass)

    title = await _find_title(session, query)
    if not title:
        return None

    page = await _fetch_summary(session, title)
    if not page or page.get("type") == "disambiguation" or not page.get("extract"):
        return None

    summary = await _summarize(hass, query, page, agent_id, persona)
    if not summary:
        return None

    content_urls = page.get("content_urls") or {}
    return {
        "v": 1,
        "type": "search",
        "query": query,
        "description": summary,
        "results": [
            {
                "title": page.get("title") or title,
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


async def _summarize(
    hass: HomeAssistant,
    query: str,
    page: dict[str, Any],
    agent_id: str,
    persona: str,
) -> str | None:
    """Ask the fallback agent to turn the real Wikipedia extract into ONE
    short spoken summary — this exact string becomes both the TTS speech and
    the on-screen description, so it must read naturally on its own."""
    prompt = (
        f"{persona}\n\n"
        "The user asked a question that needed a real factual lookup. Here is "
        f'the real Wikipedia summary for "{page.get("title") or query}":\n'
        f'{page.get("extract") or ""}\n\n'
        "Write ONE short, natural, spoken-style answer (2-3 sentences, no "
        "bullet points, no markdown, no preamble like \"according to "
        "Wikipedia\") that answers the question using this. This exact text "
        "will be spoken aloud AND shown on screen, so it must be fully "
        "self-contained and conversational on its own."
    )
    try:
        result = await conversation.async_converse(
            hass,
            prompt,
            None,
            Context(),
            agent_id=agent_id,
        )
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Nebula search: summary call failed", exc_info=True)
        return None

    if result.response.response_type == intent.IntentResponseType.ERROR:
        return None
    speech = result.response.speech or {}
    text = (speech.get("plain") or {}).get("speech")
    return text.strip() if isinstance(text, str) and text.strip() else None
