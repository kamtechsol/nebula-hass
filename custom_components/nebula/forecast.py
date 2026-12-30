"""Forecast questions over a day or a range of days, answered from the weather
entity's daily forecast — no LLM. Pure functions (dates in, sentence out);
conversation.py fetches the forecast and attaches the panel's weather screen.

    "is it gonna rain next week"     → the next 7 days, which ones look wet
    "what's the weather this weekend" → Saturday + Sunday
    "how cold will it be on friday"  → one day
    "will it snow in 3 days" / "on the 10th" / "december 12"
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december")
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a couple of": 2, "a few": 3}
# Is a question about the future at all (vs "what's the weather" = right now)?
FUTURE = re.compile(
    r"\b(tomorrow|tonight|week|weekend|days?|" + "|".join(WEEKDAYS) + "|" + "|".join(_MONTHS) +
    r"|\d{1,2}(st|nd|rd|th)|later|coming|upcoming|next|will it|going to|gonna)\b",
    re.IGNORECASE,
)

CONDITION_WORDS = {
    "partlycloudy": "partly cloudy", "clear-night": "clear", "fog": "foggy",
    "hail": "like hail", "lightning": "stormy", "lightning-rainy": "stormy",
    "pouring": "very rainy", "snowy-rainy": "sleety", "windy-variant": "windy",
    "exceptional": "unusual",
}
_WET = {"rainy", "pouring", "lightning-rainy", "snowy-rainy", "hail"}
_SNOW = {"snowy", "snowy-rainy"}


@dataclass(frozen=True)
class Span:
    start: date
    end: date      # inclusive
    label: str     # "next week", "this weekend", "Friday", ...

    @property
    def single(self) -> bool:
        return self.start == self.end


def parse_span(text: str, today: date) -> Span:
    """The days a forecast question asks about (today if it names none)."""
    t = text.lower()
    wd = today.weekday()
    if "day after tomorrow" in t:
        d = today + timedelta(days=2)
        return Span(d, d, d.strftime("%A"))
    if "tomorrow" in t:
        d = today + timedelta(days=1)
        return Span(d, d, "tomorrow")
    if "weekend" in t:
        if "next weekend" in t or wd == 6 and "this" not in t:
            sat = today + timedelta(days=(5 - wd) % 7 or 7)
            if "next weekend" in t and wd < 5:
                sat += timedelta(days=7)
        elif wd == 6:
            return Span(today, today, "this weekend")
        else:
            sat = today + timedelta(days=(5 - wd) % 7)
        return Span(sat, sat + timedelta(days=1), "next weekend" if "next weekend" in t else "this weekend")
    if m := re.search(r"\b(in|over the next|for the next|next)\s+(\d+|" + "|".join(_NUM) + r")\s+days?\b", t):
        n = int(m.group(2)) if m.group(2).isdigit() else _NUM[m.group(2)]
        if m.group(1) == "in":
            d = today + timedelta(days=n)
            return Span(d, d, d.strftime("%A"))
        return Span(today + timedelta(days=1), today + timedelta(days=n), f"the next {n} days")
    if re.search(r"\b(next week|this week|coming week|week ahead|rest of the week|later this week|"
                 r"next few days|coming days|few days|upcoming days|this coming week)\b", t):
        if "rest of the week" in t or "later this week" in t or "this week" in t and "coming" not in t:
            end = today + timedelta(days=6 - wd)
            start = today + timedelta(days=1) if end > today else today
            return Span(start, max(start, end), "the rest of the week")
        return Span(today + timedelta(days=1), today + timedelta(days=7), "the next week")
    for i, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}\b", t):
            ahead = (i - wd) % 7
            if ahead == 0 and re.search(rf"\bnext {name}\b", t):
                ahead = 7
            d = today + timedelta(days=ahead)
            return Span(d, d, "today" if ahead == 0 else name.capitalize())
    month = next((i + 1 for i, m in enumerate(_MONTHS) if re.search(rf"\b{m}\b", t)), None)
    if m := re.search(r"\b(\d{1,2})(st|nd|rd|th)?\b", t) if month else re.search(r"\b(?:the\s+)?(\d{1,2})(st|nd|rd|th)\b", t):
        day = int(m.group(1))
        y, mo = today.year, month or today.month
        try:
            d = date(y, mo, day)
            if d < today:
                d = date(y + 1, mo, day) if month else (
                    date(y + (mo == 12), mo % 12 + 1, day))
        except ValueError:
            d = None
        if d is not None:
            return Span(d, d, d.strftime("%A the ") + _ordinal(d.day))
    return Span(today, today, "today")


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _day_name(d: date, today: date) -> str:
    if d == today:
        return "today"
    if d == today + timedelta(days=1):
        return "tomorrow"
    return d.strftime("%A")


def _words(cond: str) -> str:
    return CONDITION_WORDS.get(cond, cond.replace("-", " and "))


def answer(text: str, days: list[tuple[date, dict]], span: Span, today: date) -> str | None:
    """Spoken answer for `span`, from (date, forecast-day) pairs. None if the
    forecast doesn't reach any of the asked-about days."""
    picked = [(d, f) for d, f in days if span.start <= d <= span.end]
    if not picked:
        last = max((d for d, _ in days), default=None)
        return (f"I only have the forecast through {_day_name(last, today)}."
                if last is not None and last < span.start else None)
    t = text.lower()
    rain_q = re.search(r"\b(rain|umbrella|wet|storm|showers?|drizzle)", t)
    snow_q = re.search(r"\b(snow|flurr)", t)
    if span.single:
        return _one_day(t, *picked[0], today, bool(rain_q or snow_q), bool(snow_q))

    names = [_day_name(d, today) for d, _ in picked]
    short = "" if len(picked) == (span.end - span.start).days + 1 else (
        f" (I have the forecast through {names[-1]})")
    if rain_q or snow_q:
        kind = "snow" if snow_q else "rain"
        wet = [
            (n, f.get("precipitation_probability"))
            for n, (_, f) in zip(names, picked)
            if (f.get("condition") in (_SNOW if snow_q else _WET))
            or (f.get("precipitation_probability") or 0) >= 50
        ]
        if wet:
            parts = [f"{n} ({round(p)}%)" if p is not None else n for n, p in wet]
            return f"Yes, {kind} looks likely {_join(['on ' + p if p[0].isupper() else p for p in parts])}{short}."
        best = max(((n, f.get("precipitation_probability") or 0) for n, (_, f) in zip(names, picked)),
                   key=lambda x: x[1])
        tail = f" The highest chance is {round(best[1])}% {_on(best[0])}." if best[1] else ""
        over = "over " if span.label.startswith("the ") else ""
        return f"No {kind} expected {over}{span.label}{short}.{tail}"
    his = [f["temperature"] for _, f in picked if f.get("temperature") is not None]
    los = [f["templow"] for _, f in picked if f.get("templow") is not None]
    conds = [f.get("condition") or "unknown" for _, f in picked]
    common = max(set(conds), key=conds.count)
    temps = (f", with highs from {round(min(his))}° to {round(max(his))}°" if his else "")
    if los:
        temps += f" and lows down to {round(min(los))}°"
    wet_days = [n for n, (_, f) in zip(names, picked) if f.get("condition") in _WET]
    wet = f", and rain likely {_join([_on(n) for n in wet_days])}" if wet_days else ""
    if re.search(r"\b(hot|warm)", t) and his:
        n, h = max(zip(names, his), key=lambda x: x[1])
        return f"The warmest day {span.label} is {n}, at {round(h)}°{short}."
    if re.search(r"\b(cold|cool|freez)", t) and los:
        n, lo = min(zip(names, los), key=lambda x: x[1])
        return f"The coldest {span.label} is {n}, down to {round(lo)}°{short}."
    return f"{span.label[0].upper() + span.label[1:]} looks mostly {_words(common)}{temps}{wet}{short}."


def _one_day(t: str, d: date, f: dict, today: date, precip_q: bool, snow_q: bool) -> str:
    name = _day_name(d, today)
    lead = name[0].upper() + name[1:]
    cond = _words(f.get("condition") or "unknown")
    hi, lo = f.get("temperature"), f.get("templow")
    temps = (f", with a high of {round(hi)}° and a low of {round(lo)}°" if hi is not None and lo is not None
             else f", with a high of {round(hi)}°" if hi is not None else "")
    p = f.get("precipitation_probability")
    if precip_q and p is not None:
        kind = "snow" if snow_q else "rain"
        odds = f"{'an' if round(p) in (8, 11, 18) or 80 <= p < 90 else 'a'} {round(p)}% chance of {kind} {_on(name)}"
        verdict = f"Yes, there's {odds}." if p >= 50 else f"Probably not, only {odds}."
        return f"{verdict} It looks {cond}{temps}."
    return f"{lead} looks {cond}{temps}."


def _on(name: str) -> str:
    return name if name in ("today", "tomorrow") else f"on {name}"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


if __name__ == "__main__":  # self-check: python3 forecast.py
    today = date(2026, 12, 4)  # a Friday
    assert parse_span("is it gonna rain next week", today) == Span(date(2026, 12, 5), date(2026, 12, 11), "the next week")
    assert parse_span("what's the weather this weekend", today) == Span(date(2026, 12, 5), date(2026, 12, 6), "this weekend")
    assert parse_span("weather next weekend", today).start == date(2026, 12, 12)
    assert parse_span("will it rain tomorrow", today).start == date(2026, 12, 5)
    assert parse_span("how cold on monday", today).start == date(2026, 12, 7)
    assert parse_span("weather friday", today).start == today
    assert parse_span("weather next friday", today).start == date(2026, 12, 11)
    assert parse_span("will it snow in 3 days", today).start == date(2026, 12, 7)
    assert parse_span("forecast for the next five days", today).end == date(2026, 12, 9)
    assert parse_span("weather on the 10th", today).start == date(2026, 12, 10)
    assert parse_span("weather on the 2nd", today).start == date(2027, 1, 2)
    assert parse_span("weather december 12", today).start == date(2026, 12, 12)
    assert parse_span("is it gonna rain", today) == Span(today, today, "today")
    assert parse_span("rest of the week", today).end == date(2026, 12, 6)
    fc = [(today + timedelta(days=i), {"condition": c, "temperature": 60 + i, "templow": 40 + i,
                                       "precipitation_probability": p})
          for i, (c, p) in enumerate([("sunny", 0), ("rainy", 80), ("cloudy", 10), ("partlycloudy", 20),
                                      ("rainy", 60), ("sunny", 0), ("cloudy", 5)])]
    s = answer("is it gonna rain next week", fc, parse_span("is it gonna rain next week", today), today)
    assert s.startswith("Yes, rain looks likely tomorrow (80%) and on Tuesday (60%)"), s
    assert "through Thursday" in s, s
    s = answer("is it gonna rain this weekend", fc, parse_span("this weekend", today), today)
    assert s.startswith("Yes"), s
    s = answer("will it rain on monday", fc, parse_span("monday", today), today)
    assert s.startswith("Probably not, only a 20% chance of rain on Monday"), s
    s = answer("weather on the 20th", fc, parse_span("weather on the 20th", today), today)
    assert s == "I only have the forecast through Thursday.", s
    s = answer("what's the weather next week", fc, parse_span("next week", today), today)
    assert "highs from 61° to 66°" in s and "rain likely tomorrow and on Tuesday" in s, s
    print("forecast ok")
