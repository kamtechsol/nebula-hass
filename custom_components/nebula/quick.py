"""Small answers worked out here: coin flips, dice, a random number, sunrise and sunset.

Never the cloud: a language model is bad at randomness, and it doesn't know
where this home is. Every pattern is anchored, so "turn on the porch light at
sunset" and "when is sunset in paris" pass by.

`answer()` returns the spoken reply, or None when it isn't one of these.
Checked by tests/test_quick.py.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
import re
import secrets

_WORDS = {
    w: i for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
} | {"a": 1, "an": 1, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
     "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000, "million": 1_000_000}
_MAX_ROLLS = 10
_MAX_NUMBER = 1_000_000_000

_PLEASE = r"^(?:please |can you |could you |will you |go ahead and )*"
_END = r"(?: for (?:me|us))?(?: please| now)?$"
_N = r"\d+|[a-z]+"
_COIN = re.compile(
    rf"{_PLEASE}(?:(?:flip|toss)(?: (?P<n>{_N}))? coins?|(?:flip|toss) the coin|heads or tails|coin (?:flip|toss)){_END}"
)
# "roll a die", "roll two dice", "roll a d20", "roll 2d6", "roll a 20-sided die". Whisper writes "role" and "dye" too.
_DICE = re.compile(
    rf"{_PLEASE}(?:rol[le]|throw)(?: (?P<n>a pair of|the|some|{_N}))??"
    rf"(?: ?d ?(?P<d>\d+)s?|(?: (?P<s>{_N})[ -]sided)? (?:die|dice|dye|dies)){_END}"
)
_NUM = r"[\d,]+|[a-z]+(?:[ -][a-z]+)?"
_NUMBER = re.compile(
    rf"{_PLEASE}(?:(?:pick|choose|give me|tell me|say|generate|think of|get me) )?(?:a |any )?(?:random )?number"
    rf"(?: (?:between|from) (?P<a>{_NUM}) (?:and|to|through) (?P<b>{_NUM}))?{_END}"
)
_WHEN = r"(?:what time(?:'s| is| does| did| will)?|when(?:'s| is| does| did| will)?)"
_DAY = r"(?: (?P<day>today|tonight|tomorrow|this (?:morning|evening)|tomorrow (?:morning|evening|night)))?"
_SUN = re.compile(
    rf"{_PLEASE}(?:tell me )?(?:"
    rf"{_WHEN} (?:the |today's |(?P<tom>tomorrow's ))?(?P<e1>sunset|sunrise|sun ?down|sun ?up)(?: is)?"
    rf"|{_WHEN} (?:the )?sun (?:is )?(?:going to |gonna )?(?P<e2>sets?|setting|goes down|go down|going down|rises?|rising|comes? up|coming up)"
    rf"|(?P<left>how (?:long|much time) (?:until|till|til|before|is it until|do we have until|is left until)) (?:the )?(?P<e3>sunset|sunrise|sun ?down|sun ?up|sun sets|sun goes down|sun rises|sun comes up)"
    rf"){_DAY}{_END}"
)


def _int(said: str | None, default: int) -> int | None:
    """"7", "1,000", "seven", "a hundred", "twenty five" → number; None if it isn't one."""
    if not said:
        return default
    if (digits := said.replace(",", "")).isdigit():
        return int(digits)
    total = 0
    for word in re.split(r"[ -]", said):
        if word not in _WORDS:
            return None
        value = _WORDS[word]
        total = max(total, 1) * value if value in (100, 1000, 1_000_000) else total + value
    return total


def _list(items: list) -> str:
    items = [str(i) for i in items]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _coins(n: int | None, pick: Callable[[int], int]) -> str | None:
    if n is None:
        return None
    if not 1 <= n <= _MAX_ROLLS:
        return f"I can flip up to {_MAX_ROLLS} coins at a time."
    if n == 1:
        return "Heads." if pick(2) else "Tails."
    heads = sum(pick(2) for _ in range(n))
    if heads in (0, n):
        return f"All {n} came up {'heads' if heads else 'tails'}."
    return f"{heads} heads and {n - heads} tails."


def _dice(n: int | None, sides: int | None, pick: Callable[[int], int]) -> str | None:
    if n is None or sides is None:
        return None
    if not 1 <= n <= _MAX_ROLLS:
        return f"I can roll up to {_MAX_ROLLS} dice at a time."
    if not 2 <= sides <= 1000:
        return "I can roll dice with 2 to 1,000 sides."
    rolls = [pick(sides) + 1 for _ in range(n)]
    if n == 1:
        return f"You rolled {'an' if rolls[0] in (11, 18) or str(rolls[0])[0] == '8' else 'a'} {rolls[0]}."
    return f"You rolled {_list(rolls)}. That's {sum(rolls)}."


def _spell(delta: timedelta) -> str:
    minutes = max(1, round(delta.total_seconds() / 60))
    h, m = divmod(minutes, 60)
    parts = [f"{v} {u}{'' if v == 1 else 's'}" for v, u in ((h, "hour"), (m, "minute")) if v]
    return " and ".join(parts)


def _sun(m: re.Match, now: datetime, event: Callable[[str, date], datetime | None]) -> str:
    word = m.group("e1") or m.group("e2") or m.group("e3")
    rising = bool(re.search(r"ris|up", word))
    name, verb, past = ("sunrise", "rises", "rose") if rising else ("sunset", "sets", "set")
    day = (m.group("day") or "") + (m.group("tom") or "")

    def clock(t: datetime) -> str:
        return f"{t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"

    today, tomorrow = event(name, now.date()), event(name, now.date() + timedelta(days=1))
    if "tomorrow" in day:
        return f"Tomorrow's {name} is at {clock(tomorrow)}." if tomorrow else f"There's no {name} here tomorrow."
    if today is None:
        return f"There's no {name} here today."
    if today > now:
        left = _spell(today - now)
        if m.group("left"):
            return f"About {left}. {name.capitalize()} is at {clock(today)}."
        return f"{name.capitalize()} is at {clock(today)}, in about {left}."
    if tomorrow is None:
        return f"The sun {past} at {clock(today)} today."
    if m.group("left"):
        return f"About {_spell(tomorrow - now)}. Tomorrow's {name} is at {clock(tomorrow)}."
    return f"The sun {past} at {clock(today)} today. Tomorrow it {verb} at {clock(tomorrow)}."


def answer(
    text: str,
    now: datetime,
    event: Callable[[str, date], datetime | None],
    pick: Callable[[int], int] = secrets.randbelow,
) -> str | None:
    """`event("sunset", day)` gives that day's local time; `pick(n)` a random 0..n-1."""
    t = " ".join(text.lower().replace("’", "'").strip(" .?!").split())
    if m := _COIN.match(t):
        return _coins(_int(m.group("n"), 1), pick)
    if m := _DICE.match(t):
        said = m.group("n")
        # "roll the dice" is the usual pair; "roll a dice" is one.
        pair = said in ("a pair of", "some", "the", None) and t.endswith(("dice", "dice please", "dice now", "dice for me", "dice for us"))
        n = 2 if pair else 1 if said in ("the", None) else _int(said, 1)
        return _dice(n, _int(m.group("d") or m.group("s"), 6), pick)
    if m := _NUMBER.match(t):
        low, high = _int(m.group("a"), 1), _int(m.group("b"), 10)
        if low is None or high is None or max(low, high) > _MAX_NUMBER:
            return None
        low, high = sorted((low, high))
        return f"{low + pick(high - low + 1):,}."
    if m := _SUN.match(t):
        return _sun(m, now, event)
    return None
