"""The time, the date and the weather somewhere else: "what time is it in Paris, France",
"will it rain in Texas tomorrow", "how's the weather in Europe".

Home Assistant only knows this home, and its own assistant drops the place and
answers with the home's time. States, countries and continents are in places.txt;
any other town is looked up on Open-Meteo, which gets the town's name and nothing
else. No Home Assistant in here: tests/test_places.py.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
import unicodedata

from . import forecast

_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST = "https://api.open-meteo.com/v1/forecast"
Get = Callable[[str, dict], Awaitable[dict | list]]


@dataclass(frozen=True)
class City:
    name: str
    lat: float
    lon: float
    zone: str


@dataclass(frozen=True)
class Place:
    name: str                 # "Texas", "Tokyo, Japan"
    cities: tuple[City, ...]  # the ones that stand for it

    @property
    def spoken(self) -> str:
        return f"the {self.name}" if _THE.match(self.name) else self.name

    @property
    def town(self) -> str:
        """The place with the city its weather is from: "Atlanta, Georgia"."""
        city = self.cities[0].name
        return self.name if self.name.startswith(city) else f"{city}, {self.name}"


@dataclass(frozen=True)
class Asked:
    kind: str           # "time", "date", "weather", or "other": about a place, but nothing worked out here
    place: str
    certain: bool = True  # False: "tokyo weather", which has to be a big city to count


_THE = re.compile(r"United|Netherlands|Philippines|Bahamas|Maldives|Seychelles|Gambia|Dominican|Czech|Central African|Middle East|Caribbean|East Coast|West Coast|Midwest")
_SHORT = {
    "nyc": "new york", "new york city": "new york", "manhattan": "new york", "la": "los angeles", "sf": "san francisco",
    "vegas": "las vegas", "philly": "philadelphia", "nola": "new orleans", "dc": "washington, district of columbia",
    "washington dc": "washington, district of columbia",
}


def _fold(name: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[.'’ʻ]", "", plain).replace("-", " ").lower().split()).removeprefix("the ")


def _load() -> dict[str, Place]:
    known = {}
    for line in (Path(__file__).parent / "places.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        names, cities = line.split("=", 1)
        names = [n.strip() for n in names.split("|")]
        parts = [c.rsplit(None, 3) for c in cities.split(";")]
        place = Place(names[0].removeprefix("the "), tuple(City(n.strip(), float(a), float(b), z) for n, a, b, z in parts))
        for name in names:
            known.setdefault(_fold(name), place)
    return known


KNOWN = _load()

# ------------------------------------------------------------- the question

_DAYS = "|".join(forecast.WEEKDAYS)
_MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
# When, not where: taken out before looking for the place.
_WHEN = re.compile(
    r"\b(?:(?:in|on|for|over|during|by|at|later) )*(?:the |this |next |coming )*(?:"
    r"day after tomorrow|(?:tomorrow|today|tonight)(?:'s)?(?: (?:morning|afternoon|evening|night))?|right now|now|currently|at the moment|moment|"
    r"(?:rest of the )?(?:week|weekend)(?: ahead)?|(?:few|couple of|\d+|one|two|three|four|five|six|seven|eight|nine|ten) (?:days?|hours?|weeks?)|"
    rf"(?:{_DAYS})(?: (?:morning|afternoon|evening|night))?|(?:{_MONTHS}) \d{{1,2}}(?:st|nd|rd|th)?|\d{{1,2}}(?:st|nd|rd|th)|"
    r"morning|afternoon|evening|night|celsius|fahrenheit|degrees|later|please)\b"
)
_LEAD = r"^(?:(?:hey|ok|okay|so|and|please|can you|could you|do you know|tell me|give me|show me|check) )*"
_TIME = re.compile(
    rf"{_LEAD}(?:what time (?:is it|it is)|(?:what(?:'s| is) )?(?:the )?(?:current |local |exact )?time(?: is it| it is)?|what hour is it)"
    r"(?: like)? (?:over |out |down |up |back )?(?:in|at|for|on) (?P<p>.+)$"
)
_DATE = re.compile(
    rf"{_LEAD}(?:what(?:'s| is) (?:the |today's )?(?:current )?(?:date|day)|what (?:day|date) is it|the (?:date|day))"
    r" (?:over |out |down |up |back )?(?:in|at|for) (?P<p>.+)$"
)
_WEATHER = re.compile(
    r"\b(?:weather|forecast|temperature|rain(?:ing|y)?|snow(?:ing|y)?|sunny|cloudy|windy|humid(?:ity)?|storm(?:s|ing|y)?|"
    r"umbrella|how (?:hot|cold|warm|cool)|how many degrees|(?:is|will) it (?:be |get )?(?:hot|cold|warm|cool|nice|freezing))\b"
)
_BEFORE = re.compile(rf"{_LEAD}(?:(?:what|how)(?:'s| is) )?(?:the )?(?P<p>[^\d,]+?)(?:'s)? (?:weather|forecast|temperature)(?: like)?$")
_OTHER = re.compile(r"\b(?:average|averages|usually|normally|normal|typical|typically|climate|record|ever|last|yesterday|was|were|did|does|why|history)\b")
_NOT_ASKED = re.compile(r"\b(?:song|sang|sings?|album|lyrics|movie|band|artist|remind|timer|alarm)\b")
# Never the name of a place someone asks about: this home, its rooms, and phrases.
_NOT_A_PLACE = re.compile(
    r"(?:a|an|my|our|your|his|her|their|this|that|these|those|all|any|every|me|us|it|here|there|in|on|at|for|of|to|by)\b.*|"
    r"home|house|town|outside|inside|outdoors?|indoors?|general|total|space|bed|work|school|church|class|the|like|"
    r"current|local|nice|good|bad|great|best|worst|severe|winter|summer|spring|fall|"
    r"(?:living|dining|family|bed|bath|laundry|game|guest|sun|mud|play|media)[ -]?room|kitchen|garage|office|basement|attic|"
    r"bedroom|bathroom|hallway|patio|porch|deck|yard|backyard|pool|shed|den|nursery|studio|gym|oven|fridge|freezer|shower|car"
)


def parse(text: str) -> Asked | None:
    """What is asked about which place, or None if no place is named."""
    t = " ".join(re.sub(r"[?!.;:\"“”]", "", text.lower().replace("’", "'")).split())
    if _NOT_ASKED.search(t):
        return None
    where = " ".join(_WHEN.sub(" ", t).split()).strip(" ,")
    where = re.sub(r" (?:right|like|out|outside)$", "", where)
    for kind, rule in (("time", _TIME), ("date", _DATE)):
        if m := rule.match(where):
            return _asked(kind, m.group("p"))
    if not _WEATHER.search(t):
        return None
    kind = "other" if _OTHER.search(t) else "weather"
    for m in re.finditer(r"\b(?:in|at|for|near|around|over|on|across) (?=(.+)$)", where):
        if (asked := _asked(kind, m.group(1))) is not None:
            return asked
    if (m := _BEFORE.match(where)) and (asked := _asked(kind, m.group("p"))) is not None:
        return Asked(asked.kind, asked.place, _fold(asked.place) in KNOWN)
    return None


def _asked(kind: str, place: str) -> Asked | None:
    place = re.sub(r"\s+(?:in|,)\s+|\s*,\s*", ", ", place).strip(" ,").removeprefix("the city of ")
    the = place.startswith("the ")
    if _fold(place) not in KNOWN and (the or "'s " in place or _NOT_A_PLACE.fullmatch(place) or re.search(r"\d", place) or len(place.split()) > 6):
        return None
    return Asked(kind, place)


# ------------------------------------------------------------- where it is


async def find(asked: Asked, get: Get) -> Place | None:
    """The place, or None if there's no such town."""
    name = _fold(asked.place)
    if (known := KNOWN.get(name)) is not None:
        return known
    name = _SHORT.get(name.replace(",", ""), name)
    town, _, region = (p.strip() for p in name.partition(","))
    if not region:
        if (hit := _pick(await _towns(town, get), town, "", asked.certain)) is not None:
            return hit
        words = town.split()  # "chicago illinois"
        for i in range(1, len(words)):
            if (tail := " ".join(words[i:])) in KNOWN or tail == "new york":
                town, region = " ".join(words[:i]), tail
                break
        else:
            return None
    if region in KNOWN:
        region = _fold(KNOWN[region].name).removesuffix(" state")
    return _pick(await _towns(town, get), town, region, asked.certain)


async def _towns(name: str, get: Get) -> list[dict]:
    found = await get(_GEOCODE, {"name": name, "count": 20, "language": "en", "format": "json"})
    return [r for r in found.get("results") or [] if r.get("timezone") and re.match(r"PPL|ISL|ADM|PCL", r.get("feature_code") or "")]


def _pick(towns: list[dict], name: str, region: str, certain: bool) -> Place | None:
    """The service lists the likeliest first; a town nobody lives in only counts by its exact name."""
    for r in towns:
        people, exact = r.get("population") or 0, _fold(r["name"]) == name
        if region and not any(_fold(r.get(k) or "").startswith(region) for k in ("admin1", "country")):
            continue
        if not (exact or people >= 1000) or not certain and not (exact and people >= 100_000):
            continue
        near = r.get("admin1") if r.get("country_code") in ("US", "CA") else r.get("country")
        label = r["name"] if near in (None, "", r["name"]) else "Washington, D.C." if near == "District of Columbia" else f"{r['name']}, {near}"
        return Place(label, (City(label.partition(",")[0], r["latitude"], r["longitude"], r["timezone"]),))
    return None


# ------------------------------------------------------------- the answer


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _end(said: str) -> str:
    return said if said.endswith(".") else said + "."  # "Washington, D.C."


def _per_city(place: Place, said: list[str]) -> str:
    """"3:30 PM in Texas", or "3:30 PM in Dallas and Houston and 2:30 PM in El Paso" if it differs."""
    if len(set(said)) == 1:
        return f"{said[0]} in {place.spoken}"
    return _join([f"{s} in {_join([c.name for c, x in zip(place.cities, said) if x == s])}" for s in dict.fromkeys(said)])


def tell_time(place: Place, there: list[datetime], here: date) -> str:
    """`there`: the local time in each of the place's cities. The day is added where it isn't today's."""
    clocks = [f"{t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}" for t in there]
    if len(set(clocks)) > 1 and len({t.date() for t in there}) == 1 and there[0].date() != here:
        return _end(f"It's {there[0]:%A} there: {_per_city(place, clocks)}")
    return _end("It's " + _per_city(place, [c + (f" on {t:%A}" if t.date() != here else "") for c, t in zip(clocks, there)]))


def tell_date(place: Place, there: list[datetime]) -> str:
    return _end("It's " + _per_city(place, [f"{t:%A}, {t:%B} {t.day}," for t in there]))


_CODES = {0: "sunny", 1: "sunny", 2: "partlycloudy", 3: "cloudy", 45: "fog", 48: "fog", 56: "snowy-rainy", 57: "snowy-rainy",
          65: "pouring", 66: "snowy-rainy", 67: "snowy-rainy", 82: "pouring", 95: "lightning", 96: "lightning-rainy", 99: "lightning-rainy"}


def _condition(code: int | None, night: bool = False) -> str:
    """Open-Meteo's weather code in Home Assistant's words."""
    if code is None:
        return "unknown"
    found = _CODES.get(code) or ("snowy" if 71 <= code <= 77 or code in (85, 86) else "rainy" if 51 <= code <= 82 else "cloudy")
    return "clear-night" if night and found == "sunny" else found


async def weather(place: Place, fahrenheit: bool, get: Get) -> list[dict]:
    """[{"now": …, "days": Home Assistant's daily forecast}] for each city of the place."""
    found = await get(_FORECAST, {
        "latitude": ",".join(str(c.lat) for c in place.cities),
        "longitude": ",".join(str(c.lon) for c in place.cities),
        "current": "temperature_2m,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "temperature_unit": "fahrenheit" if fahrenheit else "celsius",
        "timezone": "auto", "forecast_days": 8,
    })
    out = []
    for f in found if isinstance(found, list) else [found]:
        now, d = f["current"], f["daily"]
        night = not now["is_day"]
        out.append({
            "now": {"condition": _condition(now["weather_code"], night), "temp": round(now["temperature_2m"]), "night": night},
            "days": [
                {"datetime": day, "condition": _condition(code), "temperature": hi, "templow": lo, "precipitation_probability": p}
                for day, code, hi, lo, p in zip(d["time"], d["weather_code"], d["temperature_2m_max"], d["temperature_2m_min"],
                                                d["precipitation_probability_max"])
            ],
        })
    return out


def tell_weather(text: str, place: Place, found: list[dict]) -> tuple[str, int | None]:
    """The spoken answer, and which day it is about (None: right now)."""
    t = text.lower()
    days = [[(date.fromisoformat(d["datetime"]), d) for d in f["days"]] for f in found]
    today = days[0][0][0]  # the place's own today
    span = forecast.parse_span(text, today)
    wet = re.search(r"\b(rain|snow|umbrella|storm)", t)
    if span.label == "today" and not re.search(r"\b(will|going to|gonna|today|umbrella|chance)\b", t):
        if len(found) > 1:
            return f"Right now it's {_join([f'{_now(f)} in {c.name}' for c, f in zip(place.cities, found)])}.", None
        now, day = found[0]["now"], found[0]["days"][0]
        said = _end(f"It's {_now(found[0])} in {place.town}")
        if m := re.search(r"\b(rain|snow)ing\b", t):
            yes = ("rain" in now["condition"] or now["condition"] == "pouring") if m[1] == "rain" else "snow" in now["condition"]
            said = _end(f"{'Yes' if yes else 'No'}, it's {_now(found[0])} in {place.town}")
        return f"{said} Today's high is {round(day['temperature'])}°, and the low is {round(day['templow'])}°.", None
    focus = next((i for i, (d, _) in enumerate(days[0]) if d >= span.start), None)
    if len(found) > 1 and span.single and focus is not None and days[0][focus][0] == span.start:
        name = forecast._day_name(span.start, today)
        lead = name[0].upper() + name[1:]
        picked = [(c.name, f["days"][focus]) for c, f in zip(place.cities, found)]
        if wet and all(d["precipitation_probability"] is not None for _, d in picked):
            kind = "snow" if wet[1] == "snow" else "rain"
            return f"{lead}, the chance of {kind} is {_join([f'{d['precipitation_probability']}% in {n}' for n, d in picked])}.", focus
        return f"{lead} looks {_join([f'{forecast._words(d['condition'])} in {n}, with a high of {round(d['temperature'])}°' for n, d in picked])}.", focus
    said = forecast.answer(text, days[0], span, today) or f"I don't have a forecast for {span.label}."
    if re.match(r"(?:Yes|No|Probably|I)\b", said):
        first, _, rest = said.partition(".")
        return _end(f"{first} in {place.town}") + rest, focus
    if re.match(r"(?:The|This|Next|Today|Tomorrow)\b", said):
        said = said[0].lower() + said[1:]
    return f"In {place.town}, {said}", focus


def _now(f: dict) -> str:
    return f"{f['now']['temp']}° and {forecast._words(f['now']['condition'])}"


def screen(place: Place, found: dict, fahrenheit: bool, focus: int | None) -> dict:
    """The panel's weather card, as conversation.py makes it for this home."""
    days = [
        {
            "label": "Today" if i == 0 else date.fromisoformat(d["datetime"]).strftime("%a"),
            "condition": d["condition"], "hi": round(d["temperature"]), "lo": round(d["templow"]), "precip_pct": d["precipitation_probability"],
        }
        for i, d in enumerate(found["days"][:7])
    ]
    out = {"v": 1, "type": "weather", "entity_id": "", "location": place.town, "unit": "F" if fahrenheit else "C", "days": days, "now": found["now"]}
    return out | {"focus": focus} if focus is not None and focus < len(days) else out
