"""Privacy router + egress gateway: what may leave the home, and how.

The local agent is the only thing that talks to the cloud LLM. Before a
question goes out, `route()` decides — from Home Assistant's own registry, not
from phrasing — whether it is about the household:

* **local** — it names a household member (person entities, HA users, the
  owner in a possessive area/device name like "Sam's Bedroom"), a private zone
  or the home's location name; it asks who is home; or it asks about the state
  of a device/area in this home ("is the box fan on"). These never leave: the
  LLM couldn't see the state anyway and would only guess.
* **local, panel** — brightness, Bluetooth and "open settings"-style commands,
  which the panel itself runs; HA only acknowledges them.
* **cloud** — everything else (general knowledge, conversation). Generic words
  that happen to be device names ("how do I clean a kitchen") are fine to send.

What goes out passes through the gateway (conversation.py step 2): its own
conversation id that only ever holds cloud-bound turns, no device id, no
tools, a final `leaks()` guard, and an entry in the outgoing log
(`.storage/nebula.egress`) holding exactly what was sent.

The core (`build_vocab`, `route`, `leaks`) is pure so `test_router.py` can
check it against a labelled set without Home Assistant.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import time

LOCAL = "local"
CLOUD = "cloud"

# Names too generic to identify anyone (a "Guest" person, the "Home" zone).
_GENERIC = {
    "guest", "guests", "home", "house", "user", "admin", "owner", "family",
    "kid", "kids", "mom", "dad", "misc", "dummy room", "the", "a",
}

_PRESENCE = re.compile(
    r"\b(who'?s|who\s+is|who\s+are|any(one|body)|every(one|body)|some(one|body)|"
    r"nobody|no\s*one)\b[^.?!]{0,25}?\b(home|here|in|out|away|back|awake|asleep|up)\b",
    re.IGNORECASE,
)
# A home device/area mention plus one of these = a question about that thing's
# live state, which only the local side can answer.
_STATE = re.compile(
    r"\b(on|off|open|opened|closed|locked|unlocked|playing|paused|running|idle|"
    r"temperature|temp|humidity|brightness|bright|dim|volume|battery|status|state|"
    r"connected|online|offline)\b",
    re.IGNORECASE,
)
# Commands the panel runs on-device (PanelVoice / BtVoice) — the panel answers
# them itself, so Home Assistant's copy of the turn must not go to the cloud.
_PANEL = re.compile(
    r"\b(brightness|bluetooth|blue tooth|auto[- ]?connect)\b"
    r"|^(?=.*\b(dim|brighten|dimmer|brighter|darker)\b)(?=.*\b(screen|display|panel)\b)"
    r"|^(please\s+)?(open|show( me)?|go to|go back to|take me to|switch to|bring up|launch|"
    r"navigate to|pull up)\s+(the\s+|my\s+)?(settings|advanced settings|device hub|hub|device settings|"
    r"lights|lighting|home controls|controls|sessions|active sessions|rooms|music|sources|now playing|"
    r"player|playback|shopping list|shopping|games|game hub|twenty questions|20 questions|word chain|"
    r"memory match|nebula says|simon says|tic[- ]?tac[- ]?toe|star tap|"
    r"apps|app drawer|timers?|alarms?|reminders|equalizer|eq|radio|weather|forecast|about|"
    r"wi-?fi|wi-?fi settings|network|text size|software updates?|updates?|voice|voice settings|microphone|microphone tuning|"
    r"alarm sounds?|ring sounds?|timer sounds?|room volume|control cent(er|re) settings|comet|airplay|spotify account|"
    r"home assistant|system health|hub status|status|home|home screen|dashboard|main screen)"
    r"(\s+(screen|page|menu|app))?$"
    r"|^(please\s+)?(go (back )?home|go back|close (this|that|it)|exit)$"
    # a game by name — PanelVoice starts it; keep "play memory match" off Spotify
    r"|^(please\s+)?(let'?s|let us|i want to|can we|can i)?\s*(play|start)\s+(a game of\s+|the game\s+)?"
    r"(twenty questions|20 questions|word chain|memory match|nebula says|simon says|tic[- ]?tac[- ]?toe|star tap)"
    r"(\s+game)?$",
    re.IGNORECASE,
)
# "connect to my phone" / "play from my phone" — the panel's Bluetooth (BtVoice.USE).
_PHONE = re.compile(
    r"^(please\s+)?(play( (some |my |the )?music)?|listen|(re)?connect|switch to|disconnect)"
    r"( (to|on|over|through|via|from|with))?( (the|my))? phone$"
    r"|^(the |this |your )?(screen|display|panel)('s| is) .*\btoo (bright|dark|dim)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PanelCommand:
    """One entry of panel_commands.txt, the list the panel itself reads too."""

    id: str
    fields: dict[str, str]
    match: re.Pattern | None
    # Wordings only taken at the panel: "go to sleep" said to a phone isn't about the panel.
    here: re.Pattern | None

    @property
    def phone(self) -> bool:
        return self.fields.get("phone") == "yes"

    def examples(self, key: str) -> list[str]:
        return [e.strip() for e in self.fields.get(key, "").split("|") if e.strip()]


_POLITE = r"(?:please |can you |could you )*"


def load_panel_commands(text: str) -> list[PanelCommand]:
    words: dict[str, str] = {}
    out: list[PanelCommand] = []
    fields: dict[str, str] = {}
    rules: dict[str, list[str]] = {}

    def fill(rule: str) -> str:
        for name, value in words.items():
            rule = rule.replace(name, value)
        return rule

    def pattern(kind: str) -> re.Pattern | None:
        found = "|".join(rules.get(kind, []))
        return re.compile(rf"^{_POLITE}(?:{found})(?: please| now)?$", re.IGNORECASE) if found else None

    def close() -> None:
        if fields:
            out.append(PanelCommand(fields["id"], dict(fields), pattern("match"), pattern("here")))

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("{"):
            name, value = line.split(" = ", 1)
            words[name] = value
        elif line.startswith("["):
            close()
            fields, rules = {"id": line[1:-1]}, {}
        else:
            key, value = line.split(":", 1)
            if key in ("match", "here"):
                rules.setdefault(key, []).append(fill(value.strip()))
            else:
                fields[key] = value.strip()
    close()
    return out


PANEL_COMMANDS = load_panel_commands((Path(__file__).parent / "panel_commands.txt").read_text(encoding="utf-8"))
_ON_PANEL = [c.match for c in PANEL_COMMANDS if c.phone and c.match]
_TIMER_PAUSE = re.compile(
    rf"^{_POLITE}(pause|freeze|hold|resume|unpause|continue) ((the|my|that|this|all|both|every)( of)? )*([\w' -]+ )?timers?( please| now)?$",
    re.IGNORECASE,
)
# "how does bluetooth work" is a question about the world, not a panel command.
_ABOUT = re.compile(
    r"^(how (does|did)|why|explain|who (invented|made)|what (is|does) (bluetooth|blue tooth)"
    r"( mean| stand for)?$)", re.IGNORECASE,
)
_POSSESSIVE_OWNER = re.compile(r"\b([A-Z][\w-]{2,})'s\b")


def _norm(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def _alternation(names: set[str]) -> re.Pattern | None:
    names = {n for n in names if len(n) >= 3}
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    # Lookarounds rather than \b: names can start/end with "[" or ")".
    return re.compile(rf"(?<!\w)(?:{alts})(?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class Vocab:
    private: re.Pattern | None
    home: re.Pattern | None
    names: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Route:
    to: str
    reason: str


def build_vocab(
    *,
    people: list[str],
    places: list[str],
    home_names: list[str],
) -> Vocab:
    """people: person entities + HA users. places: zones + location name.
    home_names: areas, floors, exposed entities and their aliases."""
    # Registry alias lists can hold non-text sentinels (HA's "computed name").
    people = [n for n in people if isinstance(n, str)]
    places = [n for n in places if isinstance(n, str)]
    home_names = [n for n in home_names if isinstance(n, str)]
    private: set[str] = set()
    for name in [*people, *places]:
        name = _norm(name).strip()
        if name and name.lower() not in _GENERIC:
            private.add(name)
    for name in people:
        # First names too ("Samuel Smith" → "Samuel").
        first = _norm(name).split()[0] if name.split() else ""
        if first[:1].isupper() and first.lower() not in _GENERIC:
            private.add(first)
    home: set[str] = set()
    for name in home_names:
        name = _norm(name).strip()
        # The owner in "Sam's Bedroom" is a household member's name.
        private.update(m.group(1) for m in _POSSESSIVE_OWNER.finditer(name)
                       if m.group(1).lower() not in _GENERIC)
        if name and name.lower() not in _GENERIC:
            home.add(name)
    return Vocab(private=_alternation(private), home=_alternation(home), names=frozenset(n.lower() for n in home))


def is_panel_command(text: str) -> bool:
    """Brightness / Bluetooth / screen navigation — the panel runs these itself."""
    t = _norm(text).strip().rstrip(".?!")
    if _ABOUT.search(t):
        return False
    return bool(_PANEL.search(t) or _PHONE.search(t) or _TIMER_PAUSE.search(t) or any(r.search(t) for r in _ON_PANEL))


# Done by the panel's own code, not by a rule in the list: TimerVoice, ShoppingVoice.
_AT_PANEL = re.compile(
    rf"^{_POLITE}(?:(?:set|start|add|pause|resume|snooze|show)\b.*\b(?:timers?|alarms?)\b.*|(?:what|how (?:much|long))\b.*\b(?:timers?|alarms?)|.*\bshopping list)$",
    re.IGNORECASE,
)


def is_said_at_panel(text: str) -> bool:
    """Any command of the panel, also the ones it only takes from somebody standing in front of it."""
    t = _norm(text).strip().rstrip(".?!").lower()
    return is_panel_command(t) or bool(_AT_PANEL.search(t)) or any(
        r and r.search(t) for c in PANEL_COMMANDS for r in (c.match, c.here)
    )


# The same wordings as CameraVoice in CameraHub.kt. "open the garage" is a garage door's.
_CAM_CLOSE = re.compile(
    r"^(please )?(close|hide|stop|exit|turn off) (the |that |this )?(cameras?|live (view|feed)|(camera |video )?feed|video)$",
    re.IGNORECASE,
)
_CAM_SHOW = re.compile(
    r"^(please )?(show me|show|let me see|watch|view|display) (the |my )?(?P<cam>.+?)( camera| cam)?( live)?( view| feed| video)?$",
    re.IGNORECASE,
)
_CAM_OPEN = re.compile(
    r"^(please )?(open up|open|pull up|bring up|go to|switch to) (the |my )?(?P<cam>.+?) (camera|cam|live view|feed)$",
    re.IGNORECASE,
)
_CAM_WHO = re.compile(
    r"^(who(?:'s| is) (?:at|outside)(?: (?:the |my )?(?:front )?door)?|(?:show me|show|answer) (?:the |my )?door ?bell)$",
    re.IGNORECASE,
)


def _cam_name(name: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", re.sub(r"\b(camera|cam)\b", " ", _norm(name).lower())).split())


def is_camera_command(text: str, cams: list[dict]) -> bool:
    """A camera the panel can show (cameras.chosen), by name: the panel opens it itself."""
    if not cams:
        return False
    t = _norm(text).strip().rstrip(".?!")
    if _CAM_CLOSE.match(t):
        return True
    if _CAM_WHO.match(t):
        return any(c["doorbell"] for c in cams)
    m = _CAM_OPEN.match(t) or _CAM_SHOW.match(t)
    return bool(m) and [_cam_name(c["name"]) for c in cams].count(_cam_name(m["cam"])) == 1


def route(text: str, vocab: Vocab, command: re.Pattern, cams: list[dict] = ()) -> Route:
    t = _norm(text).strip().rstrip(".?!")
    if is_panel_command(text) or is_camera_command(text, cams):
        return Route(LOCAL, "panel")
    if vocab.private and (m := vocab.private.search(t)):
        return Route(LOCAL, f"household name {m.group(0)!r}")
    if _PRESENCE.search(t):
        return Route(LOCAL, "presence")
    if vocab.home and (m := vocab.home.search(t)) and (command.match(t) or _STATE.search(t)):
        return Route(LOCAL, f"home device {m.group(0)!r}")
    return Route(CLOUD, "general")


def leaks(text: str, vocab: Vocab) -> str | None:
    """Last check before anything is sent: a household name in it, or None."""
    m = vocab.private.search(_norm(text)) if vocab.private else None
    return m.group(0) if m else None


# ------------------------------------------------------------ Home Assistant


async def async_vocab(hass) -> Vocab:
    """The registry-derived vocabulary, rebuilt at most every 5 minutes."""
    cached = hass.data.get(_VOCAB_KEY)
    if cached and time.monotonic() - cached[0] < 300:
        return cached[1]
    from homeassistant.components.homeassistant.exposed_entities import (
        async_should_expose,
    )
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import floor_registry as fr

    people = [s.name for s in hass.states.async_all("person")]
    people += [
        u.name for u in await hass.auth.async_get_users()
        if u.name and u.is_active and not u.system_generated
    ]
    places = [s.name for s in hass.states.async_all("zone")]
    places.append(hass.config.location_name or "")

    home_names: list[str] = []
    for area in ar.async_get(hass).async_list_areas():
        home_names += [area.name, *area.aliases]
    for floor in fr.async_get(hass).async_list_floors():
        home_names += [floor.name, *floor.aliases]
    ents = er.async_get(hass)
    for state in hass.states.async_all():
        if not async_should_expose(hass, "conversation", state.entity_id):
            continue
        home_names.append(state.name)
        if (entry := ents.async_get(state.entity_id)) is not None:
            home_names += list(entry.aliases)

    vocab = build_vocab(people=people, places=places, home_names=home_names)
    hass.data[_VOCAB_KEY] = (time.monotonic(), vocab)
    return vocab


_VOCAB_KEY = "nebula_router_vocab"
_LOG_MAX = 500


class EgressLog:
    """Every request that left the home, exactly as sent (`.storage/nebula.egress`)."""

    def __init__(self, hass) -> None:
        from homeassistant.helpers.storage import Store

        self._store = Store(hass, 1, "nebula.egress")
        self._rows: list[dict] = []

    async def async_load(self) -> None:
        self._rows = (await self._store.async_load() or {}).get("rows", [])

    def record(self, to: str, sent: str) -> None:
        self._rows.append({"t": int(time.time()), "to": to, "sent": sent})
        del self._rows[:-_LOG_MAX]
        self._store.async_delay_save(lambda: {"rows": self._rows}, 10)


# Owner policy: nothing from OpenAI — not its API, models (GPT, o-series,
# gpt-oss open weights, Whisper) or OpenAI-branded integrations. Matched
# against an agent's integration name and its configured model id.
_OPENAI = re.compile(r"openai|chatgpt|whisper|\bgpt[-_ ]?(\d|oss|o\b)|^o\d(-|$)", re.IGNORECASE)


def is_openai(*names: str) -> bool:
    """True if any integration/model name belongs to OpenAI (blacklisted)."""
    return any(_OPENAI.search(n or "") for n in names)
