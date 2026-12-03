"""Nebula conversation agent.

`conversation.nebula` — one voice for the home:

1. **Local first.** Every turn is offered to Home Assistant's built-in intent
   agent. If it can act (turn on/off, set, scene, timer, exposed-entity state,
   "what's the weather") the reply comes straight back — fast, offline,
   deterministic. Device control never waits on the cloud. A sentence naming
   multiple commands at once ("turn on the lights and play some jazz") is
   split and run back through this same built-in agent, one clause at a
   time — see `multi_intent.py`.

2. **Hand off for everything else.** Forecasts, general knowledge, "is it gonna
   rain tomorrow", semi-personal questions — anything the built-in agent can't
   match is forwarded to the configured fallback conversation agent (an LLM),
   with a warm "Nebula" persona injected as the system prompt.

3. **Degrade gracefully.** If the fallback is rate-limited / unreachable, retry
   once, then give a short honest reply instead of a raw error — and local
   control still works throughout.

The panel keeps talking to HA's Assist pipeline exactly as before; point the
pipeline's conversation agent at this entity.
"""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import date, datetime, timedelta
import logging
import re

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er, intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import multi_intent, search_intent, spotify_transfer
from .learned import LearnedKnowledge
from .const import (
    CONF_ASSIST_ENABLED,
    CONF_ASSIST_FALLBACK_AGENT,
    CONF_ASSIST_PERSONA,
    DEFAULT_PERSONA,
    LEGACY_PERSONA_PREFIX,
    DOMAIN,
)
from .device import panel_device_info

_LOGGER = logging.getLogger(__name__)

BUILTIN_AGENT = "conversation.home_assistant"

# Built-in "couldn't do it" outcomes that should fall through to the LLM.
_FALL_THROUGH = {
    intent.IntentResponseErrorCode.NO_INTENT_MATCH,
    intent.IntentResponseErrorCode.NO_VALID_TARGETS,
}

# The built-in agent can also resolve a name as a device/area/person lookup
# and, when nothing matches, reply with a non-error "sorry, I'm not aware of
# any ..." sentence (response_type ACTION_DONE/QUERY_ANSWER, not ERROR)
# instead of one of the error codes above — confirmed live for a Spotify
# Connect zone name ("the void", handled by the handoff above) and for a
# public figure's name ("who is kevin hart", which should reach
# search_intent.py's Wikipedia grounding instead of dead-ending here).
# Same failure shape both times, so it's caught once here for every case.
_WAKE_TAIL = re.compile(r"^\W*(hey\s+|hi\s+|ok\s+)?(nebula|nabula|nebulah)\b[\s,.!?]*", re.IGNORECASE)
_NO_MATCH_SPEECH = re.compile(
    r"sorry.{0,40}(not aware of any|don'?t know (of )?any|couldn'?t find|"
    r"do not see|don'?t see)\b"
    # "who is kevin hart" matches the built-in presence query and gets a
    # bare "Not any" (no entities touched) — confirmed live 2026-12-03.
    r"|^\s*not any\b",
    re.IGNORECASE,
)

# Fallback-agent error shapes that are worth one retry (transient overload).
_RETRYABLE = re.compile(
    r"overload|high.demand|quota|rate.limit|resource.exhausted|too many requests"
    r"|\b(429|500|502|503|504)\b",
    re.IGNORECASE,
)

# Gemini + Google Search can take a while; past this the local agent answers.
_ASSIST_TIMEOUT = 12


async def _ready(task, wait: float):
    """The task's result if it finishes within `wait` seconds, else None."""
    if task is None:
        return None
    done, _ = await asyncio.wait({task}, timeout=wait)
    return task.result() if done else None


_FILLER = re.compile(
    r"^\s*(as an ai(?: language model)?|i'?m (?:just|only) an ai|i am an ai)[,:]?\s*",
    re.IGNORECASE,
)

# Nebula Assist visual responses (see os/COSMOS-UI.md-style plan: "Nebula
# Assist — Visual Response Screens") — cheap regex classification on the raw
# transcript, done here rather than on the panel, since this is the one place
# that already knows which agent is about to answer (or just answered).
_GREETING = re.compile(
    r"^\s*(hi|hey|hello|yo|good (morning|afternoon|evening|night)|"
    r"how(’|'| a)re you|how(’|'| i)s it going|what'?s up|"
    r"thank(s| you)( (very|so) much)?|you'?re welcome|"
    r"good (boy|girl|job)|who are you)\b",
    re.IGNORECASE,
)
_WEATHER = re.compile(
    r"\b(weather|forecast|temperature|rain(ing|y)?|snow(ing|y)?|sunny|cloudy|"
    r"windy|humid(ity)?|how (hot|cold|warm) is it|"
    r"is it (going to|gonna) (rain|snow))\b",
    re.IGNORECASE,
)
# "who sang purple rain" / "play november rain" are not forecasts.
_NOT_WEATHER = re.compile(r"\b(play|song|sang|sing|album|lyrics|movie|band|artist)\b", re.IGNORECASE)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
# HA weather condition ids → words that read naturally after "looks".
_CONDITION_WORDS = {
    "partlycloudy": "partly cloudy",
    "clear-night": "clear",
    "fog": "foggy",
    "hail": "like hail",
    "lightning": "stormy",
    "lightning-rainy": "stormy",
    "pouring": "very rainy",
    "snowy-rainy": "sleety",
    "windy-variant": "windy",
    "exceptional": "unusual",
}


def _local_date(iso: str | None) -> date | None:
    if not iso:
        return None
    try:
        return dt_util.as_local(datetime.fromisoformat(iso.replace("Z", "+00:00"))).date()
    except ValueError:
        return None


def _target_date(text: str, today: date) -> date:
    """The day a forecast question asks about: tomorrow, a weekday, else today."""
    t = text.lower()
    if "tomorrow" in t:
        return today + timedelta(days=1)
    for i, name in enumerate(_WEEKDAYS):
        if name in t:
            return today + timedelta(days=(i - today.weekday()) % 7)
    return today


def _forecast_sentence(text: str, day: dict, target: date, today: date) -> str:
    if target == today:
        lead, mid = "Today", "today"
    elif target == today + timedelta(days=1):
        lead, mid = "Tomorrow", "tomorrow"
    else:
        lead = target.strftime("%A")
        mid = f"on {lead}"
    cond = day.get("condition") or "unknown"
    cond = _CONDITION_WORDS.get(cond, cond.replace("-", " and "))
    hi, lo = day.get("temperature"), day.get("templow")
    temps = (
        f", with a high of {round(hi)}° and a low of {round(lo)}°"
        if hi is not None and lo is not None
        else f", with a high of {round(hi)}°" if hi is not None else ""
    )
    precip = day.get("precipitation_probability")
    t = text.lower()
    if precip is not None and re.search(r"\b(rain|snow|umbrella|storm)", t):
        kind = "snow" if "snow" in t else "rain"
        odds = f"{round(precip)}% chance of {kind} {mid}"
        verdict = f"Yes, there's a {odds}." if precip >= 50 else f"Probably not, only a {odds}."
        return f"{verdict} It looks {cond}{temps}."
    return f"{lead} looks {cond}{temps}."


def _attach_screen(response: intent.IntentResponse, screen: dict) -> None:
    """Patch this specific response instance so its as_dict() also carries a
    `nebula_screen` directive for the panel. Response objects here are built
    by whichever agent actually answered the turn (the built-in agent for
    weather, the fallback LLM for search/greeting) — there's no single
    construction point in this class to subclass IntentResponse at, so the
    instance's own as_dict is wrapped instead.
    """
    original_as_dict = response.as_dict

    def _as_dict_with_screen():
        d = original_as_dict()
        d.setdefault("data", {})["nebula_screen"] = screen
        return d

    response.as_dict = _as_dict_with_screen  # type: ignore[method-assign]


def _day_label(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        parsed = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if parsed.date() == dt_util.now().date():
        return "Today"
    return parsed.strftime("%a")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Nebula conversation agent."""
    if not entry.options.get(CONF_ASSIST_ENABLED, True):
        _LOGGER.debug("Nebula conversation agent disabled by options")
        return
    async_add_entities([NebulaConversationEntity(hass, entry)])


class NebulaConversationEntity(conversation.ConversationEntity):
    """Local-first router with an LLM hand-off and a Nebula persona."""

    _attr_has_entity_name = False
    _attr_name = "Nebula"
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_conversation"
        self._attr_device_info = panel_device_info()
        self._learned = LearnedKnowledge(hass)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._learned.async_load()

    @property
    def supported_languages(self) -> list[str] | str:
        # We delegate to sub-agents; accept anything and let them sort it out.
        return MATCH_ALL

    # ---------------------------------------------------------------- options

    def _opt(self, key: str, default):
        return self._entry.options.get(key, default)

    def _persona(self) -> str:
        persona = str(self._opt(CONF_ASSIST_PERSONA, DEFAULT_PERSONA)).strip()
        # Options saved before the Nebula Assist identity hold the old default
        # text verbatim; upgrade those, keep anything the owner wrote.
        return DEFAULT_PERSONA if persona.startswith(LEGACY_PERSONA_PREFIX) else persona

    def _assist_agent(self) -> str | None:
        """The AI that answers questions and conversation: the configured
        agent, else a Gemini agent, else any other — but never one with
        device control. Smart-home changes only ever go through the local
        built-in agent, so an agent that could change devices is skipped
        even when it's the one configured. None = local answers only."""
        configured = self._opt(CONF_ASSIST_FALLBACK_AGENT, "")
        ents = sorted(
            (
                ent
                for ent in er.async_get(self.hass).entities.values()
                if ent.domain == "conversation"
                and ent.entity_id not in (BUILTIN_AGENT, self.entity_id)
                and not ent.disabled
            ),
            key=lambda ent: (
                ent.entity_id != configured,
                ent.platform != "google_generative_ai_conversation",
            ),
        )
        for ent in ents:
            state = self.hass.states.get(ent.entity_id)
            features = (state.attributes.get("supported_features") or 0) if state else 0
            if features & conversation.ConversationEntityFeature.CONTROL:
                continue
            return ent.entity_id
        return None

    # ---------------------------------------------------------------- process

    async def async_process(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        text = (user_input.text or "").strip()
        # Panels stream from just before wake detection, so STT can carry the
        # wake word in ("Nebula what's the weather") — drop it.
        stripped = _WAKE_TAIL.sub("", text)
        if stripped and stripped != text:
            text = stripped
            user_input = dataclasses.replace(user_input, text=text)
        if not text:
            return self._say(user_input, "I didn't catch that.")

        # 0) Spotify Connect handoff — "move the music to the void" for a
        # zone that doesn't expose a working media_player intent through HA
        # at all (confirmed against "the void" this session) but does
        # register as a real Spotify Connect device via its C4 bridge. Must
        # run BEFORE the built-in agent ever sees the raw sentence: HA's own
        # agent tries to resolve "the void"/"the kitchen roku" as an
        # HA area or entity name, fails, and returns a non-error "sorry, I
        # don't see X" action_done response instead of falling through —
        # confirmed via live testing this session — which would otherwise
        # swallow the phrase before step 2b below ever ran. Cheap
        # regex-gated, no LLM call. See spotify_transfer.py.
        handoff = await spotify_transfer.async_maybe_handoff(self.hass, text)
        if handoff is not None:
            return self._say(user_input, handoff)

        # "play <song> on <device>" — a new track directly on a named Connect
        # device, as opposed to the handoff case above (relocating whatever's
        # already playing). Same reason this runs here, before the built-in
        # agent: it would otherwise try to resolve "the void" as an HA
        # area/entity, fail, and return a non-error "sorry" that swallows the
        # phrase. See spotify_transfer.py's module docstring.
        play_on = await spotify_transfer.async_maybe_play_on(self.hass, text)
        if play_on is not None:
            return self._say(user_input, play_on)

        # 1) built-in intent agent — device commands and "what's the weather"
        # both answer here. A weather match gets a real forecast screen
        # attached; anything else (a device command) is untouched, voice-only.
        # Always runs (the old assist_local_first option is ignored): every
        # smart-home change goes through this agent and never through an LLM.
        local = await self._converse(user_input, BUILTIN_AGENT)
        # The built-in agent answers "hello" itself ("Hello from Home
        # Assistant.", nothing touched) — greetings belong to Nebula Assist.
        chit_chat = (
            local is not None
            and _GREETING.search(text)
            and not (local.response.success_results or local.response.failed_results)
        )
        if local is not None and not chit_chat and not self._should_fall_through(local):
            if not self._is_error(local) and _WEATHER.search(text):
                await self._attach_weather_screen(local)
            return local

        # 1a) compound commands ("turn on the lights and play jazz"), split
        # locally and run clause by clause through the built-in agent only.
        compound = await self._run_compound_command(user_input, text)
        if compound is not None:
            return compound

        # 1c) anything command-shaped stays with the built-in agent's own
        # reply. The AI never gets a smart-home request — it has no device
        # control, and would only narrate a change that never happened.
        # (Not NO_VALID_TARGETS on its own: "what is the capital of france"
        # comes back as "no device called capital of france".)
        if local is not None and multi_intent.COMMAND.match(text):
            return local

        # 1b) forecast questions the built-in agent can't answer ("is it gonna
        # rain tomorrow" — it only knows current conditions). Answered straight
        # from the weather entity's forecast; no LLM, no Wikipedia. Before this,
        # they fell into step 2c's Wikipedia lookup and blew the panel's
        # think timeout summarizing some unrelated article.
        is_weather = bool(_WEATHER.search(text)) and not _NOT_WEATHER.search(text)
        if is_weather:
            forecast = await self._answer_forecast(user_input, text)
            if forecast is not None:
                return forecast

        # 2) Nebula Assist — Gemini with Google Search and NO device control
        # (see _assist_agent) — answers questions and conversation. The
        # Wikipedia lookup runs alongside it only to find a photo for the
        # answer screen (and as the offline answer if Gemini fails).
        agent = self._assist_agent()
        greeting = bool(_GREETING.search(text))
        page_task = (
            None if greeting or is_weather
            else self.hass.async_create_task(search_intent.async_find_subject(self.hass, text))
        )
        if agent:
            try:
                async with asyncio.timeout(_ASSIST_TIMEOUT):
                    llm = await self._converse_with_retry(user_input, agent)
            except TimeoutError:
                _LOGGER.info("Nebula: Nebula Assist timed out, answering locally")
                llm = None
            if llm is not None:
                llm = self._polish(llm)
                answer = (llm.response.speech or {}).get("plain", {}).get("speech") or ""
                if greeting:
                    _attach_screen(llm.response, {"v": 1, "type": "greeting"})
                    return llm
                page = await _ready(page_task, 1.5)
                if page and search_intent.page_matches(page, answer):
                    _attach_screen(llm.response, search_intent.screen_for(text, answer, page))
                # The local agent learns from the AI, so it can answer this
                # itself next time Gemini is unreachable.
                if self._learned.learn(text, answer):
                    _LOGGER.debug("Nebula: learned %r", text)
                return llm
        else:
            _LOGGER.warning(
                "Nebula: no AI agent without device control found — add a Google "
                "Gemini conversation agent with no AI tools (e.g. \"Nebula Assist\")"
            )

        # 3) local fallback: what the local agent has learned, then Wikipedia.
        if greeting:
            return self._say(user_input, "Hi, I'm Nebula Assist. How can I help?")
        known = self._learned.lookup(text)
        if known is not None:
            return self._say(user_input, known)
        page = await page_task if page_task else None
        if page:
            answer = search_intent.extract_answer(page)
            resp = intent.IntentResponse(language=user_input.language or "en")
            resp.async_set_speech(answer)
            _attach_screen(resp, search_intent.screen_for(text, answer, page))
            return conversation.ConversationResult(
                response=resp, conversation_id=user_input.conversation_id
            )
        return self._degraded(user_input)

    async def _converse_with_retry(
        self, user_input: conversation.ConversationInput, agent: str
    ) -> conversation.ConversationResult | None:
        """The fallback-agent call plus the one-retry-on-transient-overload
        behavior, factored out since three call sites need it identically."""
        llm = await self._converse(user_input, agent, persona=self._persona())
        if llm is not None and not self._is_error(llm):
            return llm
        if llm is not None and self._is_retryable(llm):
            _LOGGER.info("Nebula: fallback agent busy, retrying once")
            await asyncio.sleep(1.5)
            llm = await self._converse(user_input, agent, persona=self._persona())
            if llm is not None and not self._is_error(llm):
                return llm
        return None

    async def _run_compound_command(
        self, user_input: conversation.ConversationInput, text: str
    ) -> conversation.ConversationResult | None:
        """If `text` names multiple smart-home commands in one sentence, run
        each clause through the built-in agent — and ONLY the built-in agent:
        smart-home changes never go through an LLM — and combine into one
        result. A clause the built-in grammar can't resolve is reported as
        failed, never handed to the AI. Returns None when `text` isn't a
        compound command (see multi_intent.py)."""
        parts = multi_intent.split_compound_command(text)
        if not parts:
            return None

        spoken: list[str] = []
        failed: list[str] = []
        for part in parts:
            # Fresh conversation_id per clause so these look like independent
            # utterances rather than a continuation of one another; the real
            # user_input.context is kept as-is (its user_id matters for
            # entity-exposure/target resolution).
            sub_input = dataclasses.replace(user_input, text=part, conversation_id=None)
            sub_result = await self._converse(sub_input, BUILTIN_AGENT)
            if (
                sub_result is None
                or self._should_fall_through(sub_result)
                or self._is_error(sub_result)
            ):
                failed.append(part)
                continue
            sub_speech = (sub_result.response.speech or {}).get("plain", {}).get("speech")
            if isinstance(sub_speech, str) and sub_speech.strip():
                spoken.append(sub_speech.strip())
            sub_failed = (sub_result.response.as_dict().get("data") or {}).get("failed")
            if sub_failed:
                failed.append(part)

        # Whether anything actually succeeded — distinct from whether
        # anything had speech to say (a silent "turn on X" success has no
        # speech but must not be mistaken for a failure).
        any_succeeded = len(failed) < len(parts)

        resp = intent.IntentResponse(language=user_input.language or "en")
        message = list(spoken)
        if failed:
            # Always mention a failure verbally, even if a successful clause
            # already had its own speech — silence would otherwise be the
            # only signal something didn't work.
            message.append(
                "I couldn't do that"
                if len(failed) == 1
                else f"I couldn't do {len(failed)} of those"
            )
        if any_succeeded:
            resp.response_type = intent.IntentResponseType.ACTION_DONE
        else:
            # Nothing succeeded at all — report it honestly instead of
            # falling through to a plain answer that might narrate a false
            # success (the specific gap this branch closes).
            resp.response_type = intent.IntentResponseType.ERROR
            resp.error_code = intent.IntentResponseErrorCode.FAILED_TO_HANDLE
            if not message:
                message = ["I couldn't do any of that."]
        resp.async_set_speech(" ".join(message))

        original_as_dict = resp.as_dict

        def _as_dict_with_failed():
            d = original_as_dict()
            if failed:
                d.setdefault("data", {})["failed"] = failed
            return d

        resp.as_dict = _as_dict_with_failed  # type: ignore[method-assign]

        return conversation.ConversationResult(
            response=resp, conversation_id=user_input.conversation_id
        )

    async def _fetch_forecast(self) -> tuple[str, list[dict]] | None:
        """(entity_id, daily forecast) from the first weather entity, or None."""
        entity_ids = self.hass.states.async_entity_ids("weather")
        if not entity_ids:
            return None
        entity_id = entity_ids[0]
        forecast = await self.hass.services.async_call(
            "weather",
            "get_forecasts",
            {"type": "daily"},
            target={"entity_id": entity_id},
            blocking=True,
            return_response=True,
        )
        raw_days = ((forecast or {}).get(entity_id) or {}).get("forecast") or []
        return (entity_id, raw_days) if raw_days else None

    def _weather_screen(
        self, entity_id: str, raw_days: list[dict], focus: int | None = None
    ) -> dict:
        """`focus` = index into `days` of the day the answer is about; absent
        means current conditions (`now`). The panel's weather icon shows it."""
        state = self.hass.states.get(entity_id)
        sun = self.hass.states.get("sun.sun")
        now_temp = state.attributes.get("temperature") if state else None
        unit = (state.attributes.get("temperature_unit") if state else None) or "°F"
        days = [
            {
                "label": _day_label(d.get("datetime")),
                "condition": d.get("condition") or "unknown",
                "hi": round(d["temperature"]) if d.get("temperature") is not None else None,
                "lo": round(d["templow"]) if d.get("templow") is not None else None,
                "precip_pct": d.get("precipitation_probability"),
            }
            for d in raw_days[:7]
        ]
        screen = {
            "v": 1,
            "type": "weather",
            "entity_id": entity_id,
            "location": (state.attributes.get("friendly_name") if state else None) or "Home",
            "unit": "F" if "F" in unit else "C",
            "days": days,
            "now": {
                "condition": state.state if state else "unknown",
                "temp": round(now_temp) if isinstance(now_temp, (int, float)) else None,
                "night": bool(sun and sun.state == "below_horizon"),
            },
        }
        if focus is not None and focus < len(days):
            screen["focus"] = focus
        return screen

    async def _attach_weather_screen(
        self, result: conversation.ConversationResult
    ) -> None:
        """Best-effort: pull real multi-day forecast data and attach it as a
        `weather` screen directive. Never raises — a failure here should
        never break the weather answer itself, just leave it voice-only."""
        try:
            fc = await self._fetch_forecast()
            if fc is not None:
                _attach_screen(result.response, self._weather_screen(*fc))
        except Exception:  # noqa: BLE001 - best effort only
            _LOGGER.exception("Nebula: couldn't attach weather screen")

    async def _answer_forecast(
        self, user_input: conversation.ConversationInput, text: str
    ) -> conversation.ConversationResult | None:
        """Spoken forecast answer + weather screen, or None if there's no
        forecast for the asked-about day (caller falls back to the LLM)."""
        try:
            fc = await self._fetch_forecast()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Nebula: forecast lookup failed")
            return None
        if fc is None:
            return None
        today = dt_util.now().date()
        target = _target_date(text, today)
        idx = next(
            (i for i, d in enumerate(fc[1]) if _local_date(d.get("datetime")) == target), None
        )
        if idx is None:
            return None
        day = fc[1][idx]
        resp = intent.IntentResponse(language=user_input.language or "en")
        resp.response_type = intent.IntentResponseType.QUERY_ANSWER
        resp.async_set_speech(_forecast_sentence(text, day, target, today))
        _attach_screen(resp, self._weather_screen(*fc, focus=idx))
        return conversation.ConversationResult(
            response=resp, conversation_id=user_input.conversation_id
        )

    # ---------------------------------------------------------------- helpers

    async def _converse(
        self,
        user_input: conversation.ConversationInput,
        agent_id: str,
        persona: str | None = None,
    ) -> conversation.ConversationResult | None:
        kwargs: dict = {}
        if persona:
            kwargs["extra_system_prompt"] = persona
        try:
            return await conversation.async_converse(
                self.hass,
                user_input.text,
                user_input.conversation_id,
                user_input.context,
                language=user_input.language,
                agent_id=agent_id,
                device_id=user_input.device_id,
                **kwargs,
            )
        except TypeError:
            # Older core: no extra_system_prompt kwarg — fold persona into the text.
            try:
                text = user_input.text
                if persona:
                    text = f"[System: {persona}]\n\n{text}"
                return await conversation.async_converse(
                    self.hass,
                    text,
                    user_input.conversation_id,
                    user_input.context,
                    language=user_input.language,
                    agent_id=agent_id,
                    device_id=user_input.device_id,
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Nebula: converse via %s failed", agent_id)
                return None
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Nebula: converse via %s failed", agent_id)
            return None

    @staticmethod
    def _should_fall_through(result: conversation.ConversationResult) -> bool:
        resp = result.response
        if resp.response_type == intent.IntentResponseType.ERROR:
            return resp.error_code in _FALL_THROUGH
        speech = resp.speech or {}
        said = speech.get("plain", {}).get("speech", "")
        return bool(isinstance(said, str) and _NO_MATCH_SPEECH.search(said))

    @staticmethod
    def _is_error(result: conversation.ConversationResult) -> bool:
        return result.response.response_type == intent.IntentResponseType.ERROR

    @classmethod
    def _is_retryable(cls, result: conversation.ConversationResult) -> bool:
        if not cls._is_error(result):
            return False
        blob = " ".join(
            filter(
                None,
                [
                    str(result.response.error_code or ""),
                    result.response.speech.get("plain", {}).get("speech", "")
                    if result.response.speech
                    else "",
                ],
            )
        )
        return bool(_RETRYABLE.search(blob))

    def _polish(
        self, result: conversation.ConversationResult
    ) -> conversation.ConversationResult:
        """Trim AI-filler and tidy whitespace on the spoken reply."""
        speech = result.response.speech or {}
        plain = speech.get("plain", {})
        said = plain.get("speech")
        if isinstance(said, str) and said:
            cleaned = _FILLER.sub("", said).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            if cleaned and cleaned[0].islower():
                cleaned = cleaned[0].upper() + cleaned[1:]
            if cleaned != said:
                plain["speech"] = cleaned
                speech["plain"] = plain
                result.response.async_set_speech(cleaned)
        return result

    def _say(
        self, user_input: conversation.ConversationInput, text: str
    ) -> conversation.ConversationResult:
        resp = intent.IntentResponse(language=user_input.language or "en")
        resp.async_set_speech(text)
        return conversation.ConversationResult(
            response=resp, conversation_id=user_input.conversation_id
        )

    def _degraded(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        return self._say(
            user_input,
            "I can't reach my assistant right now, but I can still run the house. "
            "Try me again in a moment.",
        )
