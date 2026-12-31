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
   with a warm "Nebula" persona injected as the system prompt — unless
   `router.py` finds it's about the household (its people, who's home, the
   live state of its devices), which never leaves. What does leave goes in
   its own conversation with no device id, and is logged (nebula.egress).

3. **Degrade gracefully.** If the fallback is rate-limited / unreachable, retry
   once, then give a short honest reply instead of a raw error — and local
   control still works throughout.

The panel keeps talking to HA's Assist pipeline exactly as before; point the
pipeline's conversation agent at this entity.
"""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import date, datetime
import logging
import re
import time

import aiohttp

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er, intent
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from . import cameras, forecast, hearing, multi_intent, places, quick, search_intent, spotify_transfer, status
from .knowledge_intent import _KNOWLEDGE, INTENT_KNOWLEDGE
from .learned import LearnedKnowledge
from .router import (
    CLOUD, PANEL_COMMANDS, EgressLog, async_vocab, is_camera_command, is_openai, is_panel_command, is_said_at_panel, leaks, route,
)
from .const import (
    CONF_ASSIST_ENABLED,
    CONF_ASSIST_FALLBACK_AGENT,
    CONF_ASSIST_PERSONA,
    DATA_PANEL,
    DEFAULT_PERSONA,
    LEGACY_PERSONA_PREFIX,
    DOMAIN,
)
from .device import panel_device_info

_LOGGER = logging.getLogger(__name__)

BUILTIN_AGENT = "conversation.home_assistant"
# The panel woke up, but nobody said "Nebula" (VoiceService.kt): people talking, a television. Known commands
# still work; anything else is dropped without an answer and nothing goes out to the internet.
UNNAMED = "nebula-unnamed-"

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
# Misheard sentences (hearing.py): what words may turn into, and which are right as they are.
_QUESTIONS = {q for k in _KNOWLEDGE for q in k["questions"]}
_HEARD_AS = hearing.COMMAND_WORDS | hearing.words_of([e for c in PANEL_COMMANDS for e in c.examples("say")] + [*_QUESTIONS])
_AS_IS = hearing.PLAIN_WORDS | hearing.words_of(e for c in PANEL_COMMANDS for e in c.examples("not"))
_HOME_COMMAND = re.compile(r"^(?:turn|switch) (?:on|off) |^(?:turn|switch) .+ (?:on|off)$|^(?:dim|brighten|set) ", re.IGNORECASE)
# "play X on spotify" — Spotify is the service, not a device; without this the
# built-in agent looks for a media player called "spotify" and fails
# ("Sorry, I am not aware of any device called spotify").
_SERVICE_TAIL = re.compile(
    r"^(?P<cmd>(?:please\s+)?(?:play|put on|shuffle|queue|start playing|listen to)\b.+?)"
    r"\s+(?:on|from|using|with|in|via|through|off)\s+(?:my\s+|the\s+)?spotify(?:\s+(?:music|app))?\W*$",
    re.IGNORECASE,
)
# "play bohemian rhapsody" / "shuffle some jazz" — a song, artist, album or
# playlist to search for and play on the Nebula player.
_PLAY_QUERY = re.compile(
    r"^(?:please\s+)?(?:play|put on|shuffle|listen to|start playing)\s+(?:me\s+|some\s+)?(?P<q>.+?)\W*$",
    re.IGNORECASE,
)
_NOT_A_QUERY = re.compile(r"^(it|this|that|music|something|anything|again|the next song|next|previous)$", re.IGNORECASE)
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


def _local_date(iso: str | None) -> date | None:
    if not iso:
        return None
    try:
        return dt_util.as_local(datetime.fromisoformat(iso.replace("Z", "+00:00"))).date()
    except ValueError:
        return None


def _attach_screen(response: intent.IntentResponse, screen: dict) -> None:
    _attach(response, "nebula_screen", screen)


def _attach(response: intent.IntentResponse, key: str, value: dict | str | bool) -> None:
    """Patch this specific response instance so its as_dict() also carries a
    `nebula_screen` (or `nebula_heard`, `nebula_dropped`) directive for the panel. Response objects here are built
    by whichever agent actually answered the turn (the built-in agent for
    weather, the fallback LLM for search/greeting) — there's no single
    construction point in this class to subclass IntentResponse at, so the
    instance's own as_dict is wrapped instead.
    """
    original_as_dict = response.as_dict

    def _as_dict_with_screen():
        d = original_as_dict()
        d.setdefault("data", {})[key] = value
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
        # Pin the id: newer HA prefixes the device name ("conversation.nebula_panel_nebula")
        # on a fresh install, which breaks every voice assistant pointed at conversation.nebula.
        self.entity_id = "conversation.nebula"
        self._learned = LearnedKnowledge(hass)
        self._egress = EgressLog(hass)
        # Panel conversation id → the cloud's own conversation id, so follow-ups
        # keep context while the LLM's history only ever holds cloud-bound turns.
        self._cloud_conv: dict[str, tuple[str, float]] = {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._learned.async_load()
        await self._egress.async_load()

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
            if self._openai_backed(ent):
                _LOGGER.warning("Nebula: skipping %s — OpenAI is blacklisted", ent.entity_id)
                continue
            return ent.entity_id
        return None

    def _openai_backed(self, ent: er.RegistryEntry) -> bool:
        """Blacklist check: the integration itself, or the model it's set to
        (OpenAI-compatible routers like OpenRouter/LiteLLM can still point at
        a GPT model)."""
        names = [ent.platform]
        entry = (
            self.hass.config_entries.async_get_entry(ent.config_entry_id)
            if ent.config_entry_id else None
        )
        if entry is not None:
            names.append(entry.domain)
            blobs = [entry.data, entry.options] + [
                sub.data for sub in getattr(entry, "subentries", {}).values()
            ]
            names += [
                v for b in blobs for k, v in b.items()
                if isinstance(v, str) and ("model" in k or k in ("base_url", "url", "host"))
            ]
        return is_openai(*names)

    # ---------------------------------------------------------------- process

    async def async_process(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        text = (user_input.text or "").strip()
        # Panels stream from just before wake detection, so STT can carry the
        # wake word in ("Nebula what's the weather") — drop it.
        stripped = hearing.WAKE.sub("", text)
        if stripped and stripped != text:
            text = stripped
            user_input = dataclasses.replace(user_input, text=text)
        if (m := _SERVICE_TAIL.match(text)) is not None:
            text = m.group("cmd").strip()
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

        # 0a) the panel's own controls (brightness, Bluetooth, screens). Said at
        # the panel, it runs them before HA hears the turn; said to the phone
        # app or sidebar, pass them on. Before the built-in agent can claim one ("set the brightness to 40%" → "couldn't understand").
        cams = cameras.chosen(self.hass)
        if is_panel_command(text) or is_camera_command(text, cams):
            said = await self._run_on_panel(user_input, text)
            if said is not None:
                return self._say(user_input, said)

        # 0a') coin flips, dice, a random number, sunrise and sunset (quick.py).
        # Before the built-in agent, which can take them for a device it doesn't know.
        said = quick.answer(text, dt_util.now(), self._sun_event)
        if said is not None:
            return self._say(user_input, said, query=True)

        unnamed = (user_input.conversation_id or "").startswith(UNNAMED)

        # 0a'') the time or the weather in another place ("what time is it in Paris").
        # The built-in agent drops the place and answers for this home.
        elsewhere = await self._elsewhere(text)
        if unnamed and elsewhere is not None:
            return self._drop(user_input)  # the place name would go out
        if elsewhere is not None and elsewhere.kind != "other":
            answered = await self._answer_elsewhere(user_input, text, elsewhere)
            if answered is not None:
                return answered
            elsewhere = None  # "tokyo weather", but no such city: an ordinary question

        # 0b) a forecast for a named day or range ("is it gonna rain next week")
        # — the built-in agent would answer with current conditions instead.
        is_weather = bool(_WEATHER.search(text)) and not _NOT_WEATHER.search(text) and elsewhere is None
        if is_weather and forecast.FUTURE.search(text):
            answered = await self._answer_forecast(user_input, text)
            if answered is not None:
                return answered

        # 1) built-in intent agent — device commands and "what's the weather"
        # both answer here. A weather match gets a real forecast screen
        # attached; anything else (a device command) is untouched, voice-only.
        # Always runs (the old assist_local_first option is ignored): every
        # smart-home change goes through this agent and never through an LLM.
        local = await self._converse(user_input, BUILTIN_AGENT)
        # The built-in agent answers "hello" itself ("Hello from Home
        # Assistant.", nothing touched) — greetings belong to Nebula Assist,
        # except the ones with their own answer in knowledge_intent.py.
        known = (
            local is not None
            and local.response.intent is not None
            and local.response.intent.intent_type == INTENT_KNOWLEDGE
        )
        if unnamed and known:
            return self._drop(user_input)  # "thank you", said to somebody else
        chit_chat = (
            local is not None
            and not known
            and _GREETING.search(text)
            and not (local.response.success_results or local.response.failed_results)
        )
        if local is not None and not chit_chat and not self._should_fall_through(local) and not (unnamed and self._is_error(local)):
            if not self._is_error(local) and _WEATHER.search(text):
                await self._attach_weather_screen(local)
            elif known and _GREETING.search(text):
                _attach_screen(local.response, {"v": 1, "type": "greeting"})
            return local

        # 1a') nobody knows this sentence: was it misheard? ("open sittings", "turn on the kitchen lice")
        heard = await self._misheard(user_input, text, cams)
        if heard is not None:
            return heard

        # 1a) compound commands ("turn on the lights and play jazz"), split
        # locally and run clause by clause through the built-in agent only.
        compound = await self._run_compound_command(user_input, text)
        if compound is not None:
            return compound

        if unnamed and not is_weather:
            return self._drop(user_input)

        # 1b') "play <song/artist/playlist>": the built-in agent only plays on
        # players that support media search, which the Nebula player doesn't,
        # so it can't place these. Search + play on the Nebula player instead
        # (the panel picks the top Spotify result). Local; never the AI.
        if (m := _PLAY_QUERY.match(text)) and not _NOT_A_QUERY.match(m.group("q")):
            played = await self._play_query(m.group("q"))
            if played is not None:
                return self._say(user_input, played)

        # 1c) anything command-shaped stays with the built-in agent's own
        # reply. The AI never gets a smart-home request — it has no device
        # control, and would only narrate a change that never happened.
        # (Not NO_VALID_TARGETS on its own: "what is the capital of france"
        # comes back as "no device called capital of france".)
        if local is not None and multi_intent.COMMAND.match(text):
            return local

        # 1b) the home's state, read locally: device status, "what's on in the
        # kitchen", Home Assistant server status. Never the cloud.
        try:
            said = await status.answer(self.hass, text)
        except Exception:  # noqa: BLE001 - a status read must never break the turn
            _LOGGER.exception("Nebula: status answer failed")
            said = None
        if said is not None:
            return self._say(user_input, said, query=True)

        # 1e) forecast questions the built-in agent can't answer ("is it gonna
        # rain" with no date — it only knows current conditions). Answered from
        # the weather entity's forecast (forecast.py); no LLM, no Wikipedia.
        if is_weather:
            answered = await self._answer_forecast(user_input, text)
            if answered is not None:
                return answered

        if unnamed:
            return self._drop(user_input)

        # 1d) privacy router (router.py): anything about the household — its
        # people, who's home, the live state of its devices — never leaves.
        vocab = await async_vocab(self.hass)
        where = route(text, vocab, multi_intent.COMMAND, cams)
        if where.to != CLOUD:
            _LOGGER.debug("Nebula: kept local (%s): %r", where.reason, text)
            if local is not None and not self._is_error(local) and where.reason == "presence":
                return local
            if where.reason == "panel":
                return self._say(user_input, "I don't know how to do that on the panel yet.")
            return self._say(
                user_input,
                "I couldn't answer that here, and I keep questions about your "
                "household off the cloud.",
            )

        # 2) Nebula Assist — Gemini with Google Search and NO device control
        # (see _assist_agent) — answers questions and conversation. The
        # Wikipedia lookup runs alongside it only to find a photo for the
        # answer screen (and as the offline answer if Gemini fails).
        agent = self._assist_agent()
        greeting = bool(_GREETING.search(text))
        if (leak := leaks(text, vocab)) is not None:  # router said cloud; belt and braces
            _LOGGER.warning("Nebula: blocked egress containing %r", leak)
            return self._degraded(user_input)
        page_task = None
        if not (greeting or is_weather):
            self._egress.record("wikipedia", text)
            page_task = self.hass.async_create_task(search_intent.async_find_subject(self.hass, text))
        if agent:
            # The gateway: the cloud's own conversation, no device id, logged.
            cloud_input = dataclasses.replace(
                user_input,
                conversation_id=self._cloud_conversation(user_input.conversation_id),
                device_id=None,
            )
            self._egress.record(agent, text)
            try:
                async with asyncio.timeout(_ASSIST_TIMEOUT):
                    llm = await self._converse_with_retry(cloud_input, agent)
            except TimeoutError:
                _LOGGER.info("Nebula: Nebula Assist timed out, answering locally")
                llm = None
            if llm is not None:
                self._remember_cloud(user_input.conversation_id, llm.conversation_id)
                llm = dataclasses.replace(llm, conversation_id=user_input.conversation_id)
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
        if page and search_intent.answers(page, text):
            answer = search_intent.extract_answer(page)
            resp = intent.IntentResponse(language=user_input.language or "en")
            resp.async_set_speech(answer)
            _attach_screen(resp, search_intent.screen_for(text, answer, page))
            return conversation.ConversationResult(
                response=resp, conversation_id=user_input.conversation_id
            )
        if agent is None:
            return self._say(
                user_input,
                "I can't answer that yet. Finish setting up Nebula Assist in Home Assistant first.",
            )
        return self._degraded(user_input)

    async def _misheard(
        self, user_input: conversation.ConversationInput, text: str, cams: list[dict]
    ) -> conversation.ConversationResult | None:
        """Do what was probably said, if that is a sentence Nebula knows. See hearing.py."""
        if multi_intent.split_compound_command(text):
            return None
        vocab = await async_vocab(self.hass)
        names = hearing.words_of(vocab.names)

        def at_panel(s: str) -> bool:
            return is_said_at_panel(s) or is_camera_command(s, cams)

        def home(s: str) -> bool:
            # a name from this home, and nothing left over that isn't part of a command
            return bool(_HOME_COMMAND.match(s) and vocab.home and vocab.home.search(s)) and hearing.only_command_words(vocab.home.sub(" ", s))

        if at_panel(text) or text.lower().strip(" .?!") in _QUESTIONS:
            return None  # heard right, it just couldn't be done
        said = await self.hass.async_add_executor_job(
            hearing.best, text, _HEARD_AS | names, _AS_IS, lambda s: at_panel(s) or s in _QUESTIONS or home(s)
        )
        if said is None:
            return None
        _LOGGER.debug("Nebula: heard %r, taken as %r", text, said)
        meant = dataclasses.replace(user_input, text=said)
        if not at_panel(said):
            result = await self._converse(meant, BUILTIN_AGENT)
            return None if result is None or self._is_error(result) or self._should_fall_through(result) else result
        panel = self.hass.data.get(DOMAIN, {}).get(DATA_PANEL)
        if panel is not None and user_input.device_id and user_input.device_id == panel.device_id:
            # Said at the panel, which does its own commands: it takes `nebula_heard` as if it had been said.
            result = self._say(user_input, f"Did you mean “{said}”?", query=True)
            _attach(result.response, "nebula_heard", said)
            return result
        reply = await self._run_on_panel(meant, said) if is_panel_command(said) or is_camera_command(said, cams) else None
        return self._say(user_input, reply) if reply is not None else None

    def _sun_event(self, name: str, day: date) -> datetime | None:
        when = get_astral_event_date(self.hass, name, day)
        return dt_util.as_local(when) if when else None

    async def _run_on_panel(
        self, user_input: conversation.ConversationInput, text: str
    ) -> str | None:
        """Have the panel run one of its own commands; its answer, or None if
        it's a wording the panel doesn't know (or it already passed on it)."""
        panel = self.hass.data.get(DOMAIN, {}).get(DATA_PANEL)
        if panel is None:
            return "The panel isn't connected right now."
        if user_input.device_id and user_input.device_id == panel.device_id:
            return None
        try:
            return await panel.run_text(text)
        except ConnectionError:
            return "The panel isn't connected right now."
        except TimeoutError:
            return "The panel didn't answer. Its app may need an update."

    async def _play_query(self, query: str) -> str | None:
        """Search-and-play `query` on this integration's media player."""
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "media_player", DOMAIN, f"{self._entry.entry_id}_media_player"
        )
        if entity_id is None:
            return None
        try:
            await self.hass.services.async_call(
                "media_player",
                "play_media",
                {"entity_id": entity_id, "media_content_type": "music", "media_content_id": query},
                blocking=True,
            )
        except Exception:  # noqa: BLE001 - fall back to the built-in agent's reply
            _LOGGER.warning("Nebula: couldn't play %r", query, exc_info=True)
            return None
        return f"Playing {query}."

    def _cloud_conversation(self, conv_id: str | None) -> str | None:
        hit = self._cloud_conv.get(conv_id or "")
        return hit[0] if hit and time.monotonic() - hit[1] < 300 else None

    def _remember_cloud(self, conv_id: str | None, cloud_id: str | None) -> None:
        if conv_id and cloud_id:
            self._cloud_conv[conv_id] = (cloud_id, time.monotonic())
            if len(self._cloud_conv) > 50:
                del self._cloud_conv[min(self._cloud_conv, key=lambda k: self._cloud_conv[k][1])]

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

    async def _elsewhere(self, text: str) -> places.Asked | None:
        """A question about a place outside this home; its rooms, devices and zones aren't."""
        asked = None if multi_intent.COMMAND.match(text) else places.parse(text)
        if asked is None:
            return None
        name = asked.place.removeprefix("the ")
        zones = {z.name.lower() for z in self.hass.states.async_all("zone")}
        if name in zones or name in (await async_vocab(self.hass)).names:
            return None
        return asked

    async def _answer_elsewhere(
        self, user_input: conversation.ConversationInput, text: str, asked: places.Asked
    ) -> conversation.ConversationResult | None:
        """Only the name of the place goes out, to the weather service."""
        session = async_get_clientsession(self.hass)

        async def get(url: str, params: dict) -> dict | list:
            self._egress.record("open-meteo", params.get("name") or f"{params['latitude']} {params['longitude']}")
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=6)) as reply:
                reply.raise_for_status()
                return await reply.json()

        try:
            place = await places.find(asked, get)
            if place is None:
                return None if not asked.certain else self._say(user_input, f"I couldn't find a place called {asked.place.title()}.", query=True)
            if asked.kind != "weather":
                there = [dt_util.now(await dt_util.async_get_time_zone(c.zone)) for c in place.cities]
                said = places.tell_time(place, there, dt_util.now().date()) if asked.kind == "time" else places.tell_date(place, there)
                return self._say(user_input, said, query=True)
            unit = self.hass.config.units.temperature_unit
            found = await places.weather(place, "F" in unit, get)
        except (aiohttp.ClientError, TimeoutError, KeyError, ValueError, TypeError):
            _LOGGER.warning("Nebula: couldn't look up %r", asked.place, exc_info=True)
            return None if not asked.certain else self._say(user_input, f"I couldn't look up {asked.place.title()} right now.", query=True)
        said, focus = places.tell_weather(text, place, found)
        result = self._say(user_input, said, query=True)
        if len(found) == 1:  # the panel's weather icon shows one place
            _attach_screen(result.response, places.screen(place, found[0], "F" in unit, focus))
        return result

    async def _fetch_forecast(self) -> tuple[str, list[dict]] | None:
        """(entity_id, daily forecast) from the first weather entity, or None."""
        entity_ids = self.hass.states.async_entity_ids("weather")
        if not entity_ids:
            return None
        entity_id = entity_ids[0]
        reply = await self.hass.services.async_call(
            "weather",
            "get_forecasts",
            {"type": "daily"},
            target={"entity_id": entity_id},
            blocking=True,
            return_response=True,
        )
        raw_days = ((reply or {}).get(entity_id) or {}).get("forecast") or []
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
        span = forecast.parse_span(text, today)
        days = [(d, f) for f in fc[1] if (d := _local_date(f.get("datetime"))) is not None]
        said = forecast.answer(text, days, span, today)
        if said is None:
            return None
        idx = next((i for i, (d, _) in enumerate(days) if d >= span.start), None)
        resp = intent.IntentResponse(language=user_input.language or "en")
        resp.response_type = intent.IntentResponseType.QUERY_ANSWER
        resp.async_set_speech(said)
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
        self, user_input: conversation.ConversationInput, text: str, query: bool = False
    ) -> conversation.ConversationResult:
        resp = intent.IntentResponse(language=user_input.language or "en")
        if query:
            resp.response_type = intent.IntentResponseType.QUERY_ANSWER
        resp.async_set_speech(text)
        return conversation.ConversationResult(
            response=resp, conversation_id=user_input.conversation_id
        )

    def _drop(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        """Not said to Nebula: no answer. What was said isn't logged either."""
        _LOGGER.debug("Nebula: nobody said the name, dropped")
        result = self._say(user_input, "", query=True)
        _attach(result.response, "nebula_dropped", True)
        return result

    def _degraded(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        return self._say(
            user_input,
            "I can't reach my assistant right now, but I can still run the house. "
            "Try me again in a moment.",
        )
