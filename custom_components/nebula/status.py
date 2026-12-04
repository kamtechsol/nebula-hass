"""Local answers about the home's state — read straight from Home Assistant,
never the cloud.

* Device status: "what's the status of the box fan", "is the front porch on",
  "how's the living room", "what's on in the kitchen", "which lights are on".
  Only entities exposed to Assist are read.
* Server status: "home assistant status", "is the server up", "how's the hub
  doing" — version, uptime, pending updates, unresponsive devices, load.

`answer()` returns the spoken reply, or None when the question isn't one of
these (or names nothing it can find), so the caller moves on.
"""

from __future__ import annotations

from difflib import get_close_matches
import re

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

_LOADED_AT = dt_util.utcnow()  # integration load ≈ Home Assistant start

SERVER_Q = re.compile(
    r"^(what'?s |what is |give me |check )?(the )?(home assistant|server|hub|system)( server)? (status|health|version)$"
    r"|\b(is|are) (the )?(home assistant|server|hub|system)( server)? (up|running|online|ok|okay|healthy|working|alive|down)\b"
    r"|^how('?s| is) (the )?(home assistant|server|hub|system)( server)?( doing| running)?$"
    r"|^(server|system|home assistant) status$|\bhome assistant version\b",
    re.IGNORECASE,
)
_STATUS_Q = re.compile(
    r"^(what'?s|what is|tell me|give me|check)\s+(the\s+)?(status|state)\s+of\s+(?P<a>.+)$"
    r"|^(status|state)\s+of\s+(?P<b>.+)$"
    r"|^(how'?s|how is)\s+(?P<c>.+?)(\s+doing)?$"
    r"|^(is|are)\s+(?P<d>.+?)\s+(on|off|open|closed|locked|unlocked|playing|paused|running|idle|"
    r"connected|online|offline|available|working)(\s+right now|\s+still)?$"
    r"|^(what'?s|what is)\s+(?P<e>.+?)\s+(set to|at|doing|reading|playing)$",
    re.IGNORECASE,
)
_WHATS_ON = re.compile(
    r"^(what'?s|what is|which\s+\w+\s+(are|is)|what\s+\w+\s+(are|is)|are any\s+\w+|is anything)\s+"
    r"(still\s+)?(on|running|open|playing)(\s+(in|at)\s+(?P<area>.+))?$",
    re.IGNORECASE,
)
_ARTICLE = re.compile(r"^(the|my|our)\s+", re.IGNORECASE)
_ACTIVE = {
    "light": {"on"}, "switch": {"on"}, "fan": {"on"}, "media_player": {"playing", "paused", "on"},
    "cover": {"open", "opening"}, "climate": {"heat", "cool", "heat_cool", "auto", "dry", "fan_only"},
    "lock": {"unlocked"}, "input_boolean": {"on"},
}
_STATUS_DOMAINS = {*_ACTIVE, "sensor", "binary_sensor", "lock", "vacuum", "water_heater",
                   "humidifier", "number", "input_number", "select", "input_select", "alarm_control_panel"}


def _clean(s: str) -> str:
    return _ARTICLE.sub("", s.replace("’", "'").strip(" ?.!")).strip()


async def answer(hass: HomeAssistant, text: str) -> str | None:
    t = text.strip().rstrip("?.!")
    if SERVER_Q.search(t):
        return await _server(hass)
    if m := _WHATS_ON.match(t):
        area = _clean(m.group("area") or "")
        domain = _domain_word(t)
        return _whats_on(hass, area, domain)
    if m := _STATUS_Q.match(t):
        target = _clean(next(g for g in m.group("a", "b", "c", "d", "e") if g))
        if not target or re.search(r"\b(weather|it|you|things|everything)\b", target, re.I):
            return None
        if (area := _find_area(hass, target)) is not None:
            return _whats_on(hass, area.name, None)
        if (st := _find_entity(hass, target)) is not None:
            return describe(st)
    return None


# ------------------------------------------------------------------ devices


def _exposed(hass: HomeAssistant) -> list[State]:
    return [
        s for s in hass.states.async_all()
        if s.domain in _STATUS_DOMAINS and async_should_expose(hass, "conversation", s.entity_id)
    ]


def _find_area(hass: HomeAssistant, target: str):
    t = target.lower()
    for area in ar.async_get(hass).async_list_areas():
        if t in (area.name.lower().replace("’", "'"), *(a.lower() for a in area.aliases if isinstance(a, str))):
            return area
    return None


def _find_entity(hass: HomeAssistant, target: str) -> State | None:
    ents = er.async_get(hass)
    names: dict[str, State] = {}
    for s in _exposed(hass):
        names[s.name.lower().replace("’", "'")] = s
        if (entry := ents.async_get(s.entity_id)) is not None:
            for alias in entry.aliases:
                if isinstance(alias, str):
                    names[alias.lower()] = s
    t = target.lower()
    if t in names:
        return names[t]
    # "porch" → "Front Porch"; "the box fan socket" → "Box Fan"
    contained = [n for n in names if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", n)
                 or re.search(rf"(?<!\w){re.escape(n)}(?!\w)", t)]
    if contained:
        return names[max(contained, key=len)]
    close = get_close_matches(t, list(names), n=1, cutoff=0.75)
    return names[close[0]] if close else None


def _area_of(hass: HomeAssistant, entity_id: str) -> str | None:
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    area_id = entry.area_id
    if area_id is None and entry.device_id:
        dev = dr.async_get(hass).async_get(entry.device_id)
        area_id = dev.area_id if dev else None
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


def _domain_word(t: str) -> str | None:
    t = t.lower()
    for word, dom in (("light", "light"), ("lamp", "light"), ("fan", "fan"), ("switch", "switch"),
                      ("tv", "media_player"), ("speaker", "media_player"), ("music", "media_player"),
                      ("door", "lock"), ("lock", "lock"), ("blind", "cover"), ("shade", "cover")):
        if re.search(rf"\b{word}s?\b", t):
            return dom
    return None


def _whats_on(hass: HomeAssistant, area: str, domain: str | None) -> str:
    on = [
        s for s in _exposed(hass)
        if s.domain in _ACTIVE and s.state in _ACTIVE[s.domain]
        and (domain is None or s.domain == domain)
        and (not area or (_area_of(hass, s.entity_id) or "").lower().replace("’", "'") == area.lower())
    ]
    where = f" in the {area}" if area else ""
    what = {"light": "lights", "fan": "fans", "switch": "switches", "media_player": "players",
            "lock": "locks", "cover": "covers"}.get(domain or "", "")
    if not on:
        return f"No {what or 'devices'} are on{where}." if what else f"Nothing is on{where}."
    names = [s.name for s in on]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    if len(names) > 6:
        listed = ", ".join(names[:5]) + f" and {len(names) - 5} more"
    verb = "is" if len(names) == 1 else "are"
    return f"{listed} {verb} on{where}."


def describe(st: State) -> str:
    name, s, a, dom = st.name, st.state, st.attributes, st.domain
    if s in ("unavailable", "unknown"):
        return f"{name} isn't responding right now."
    if dom == "light" and s == "on" and a.get("brightness") is not None:
        return f"{name} is on at {round(a['brightness'] / 2.55)}%."
    if dom == "fan" and s == "on" and a.get("percentage") is not None:
        return f"{name} is on at {round(a['percentage'])}%."
    if dom == "climate":
        tgt, cur = a.get("temperature"), a.get("current_temperature")
        out = f"{name} is set to {s.replace('_', ' ')}"
        out += f" at {tgt}°" if tgt is not None else ""
        out += f", and it's {cur}° now" if cur is not None else ""
        return out + "."
    if dom == "media_player" and s == "playing" and a.get("media_title"):
        by = f" by {a['media_artist']}" if a.get("media_artist") else ""
        return f"{name} is playing {a['media_title']}{by}."
    if dom == "cover" and a.get("current_position") is not None and s == "open":
        return f"{name} is {a['current_position']}% open."
    if dom == "binary_sensor":
        dc = a.get("device_class")
        words = {
            ("door", "window", "opening", "garage_door"): ("open", "closed"),
            ("motion", "occupancy", "presence"): ("detecting someone", "clear"),
            ("connectivity",): ("connected", "disconnected"),
            ("lock",): ("unlocked", "locked"),
            ("moisture",): ("wet", "dry"),
        }
        for classes, (yes, no) in words.items():
            if dc in classes:
                return f"{name} is {yes if s == 'on' else no}."
    if dom in ("sensor", "number", "input_number"):
        unit = a.get("unit_of_measurement") or ""
        sep = "" if unit in ("%", "°F", "°C", "°") else " "
        return f"{name} is {s}{sep}{unit}.".replace(" .", ".")
    return f"{name} is {s.replace('_', ' ')}."


# ------------------------------------------------------------------- server


async def _server(hass: HomeAssistant) -> str:
    up = dt_util.utcnow() - _LOADED_AT
    hours, mins = int(up.total_seconds() // 3600), int(up.total_seconds() // 60 % 60)
    uptime = (f"{hours // 24} days" if hours >= 48 else
              f"{hours} hours" if hours >= 2 else f"{hours * 60 + mins} minutes")
    out = [f"Home Assistant {HA_VERSION} is running, up {uptime}."]
    updates = [s.name for s in hass.states.async_all("update") if s.state == "on"]
    if updates:
        out.append(f"{len(updates)} update{'s are' if len(updates) > 1 else ' is'} available"
                   + (f": {', '.join(updates[:3])}." if len(updates) <= 3 else "."))
    down = [s.name for s in _exposed(hass) if s.state == "unavailable"]
    if down:
        out.append(f"{down[0]} isn't responding." if len(down) == 1 else
                   f"{len(down)} devices aren't responding, including {down[0]}.")
    else:
        out.append("All your devices are responding.")
    load = []
    for key, label in (("processor_use", "CPU"), ("memory_use_percent", "memory"), ("disk_use_percent", "disk")):
        st = next((s for s in hass.states.async_all("sensor") if s.entity_id.endswith(key)), None)
        if st and st.state not in ("unavailable", "unknown"):
            load.append(f"{label} {round(float(st.state))}%")
    if load:
        out.append("Load: " + ", ".join(load) + ".")
    return " ".join(out)
