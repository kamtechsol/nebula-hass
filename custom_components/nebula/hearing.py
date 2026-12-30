"""What was probably said, when speech recognition got a word or two wrong.

"open sittings" → "open settings". Nothing is guessed freely: a word may only turn
into one that *sounds* alike and that Nebula knows (its commands, its knowledge
base, the names in this home), and the caller only accepts a result that is a
sentence it already knows. What can't be worked out that way is in misheard.txt. A word Nebula knows is taken as heard. Runs after every
exact rule has passed and before the cloud. No Home Assistant in here:
tests/test_hearing.py.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import lru_cache
from itertools import product
from pathlib import Path
import re

# "Hey Nebula" as speech recognition writes it: "And nebula", "A nebular", "Um. Hey Nebula. Hey Nebula". VoiceService.kt has the same.
WAKE = re.compile(
    r"^\W*(?:(?:(?:hey|hay|hi|he|ok|okay|a|ah|an|and|in|uh|um|mm|hmm|oh|yeah|then|they)\W+){0,3}n[aeiu]+b+[aeiou]+l[aeou]\w*\b\W*)+",
    re.IGNORECASE,
)
# Said around a command without meaning anything.
_LEAD = {"and", "so", "um", "uh", "mm", "hmm", "oh", "well", "but", "then", "now", "okay", "ok", "hey", "hi", "yeah", "ah", "a", "the", "just", "please"}
_TAIL = {"um", "uh", "mm", "please", "now", "thanks", "okay", "nebula", "and", "the"}
# Never on a guess: what can't be taken back or lets somebody in.
RISKY = re.compile(
    r"\b(un)?lock|\b(garage|gate|doors?|alarm system|arm|disarm|valve|oven|stove|heater|forget|delete|erase|clear|remove|wipe|reset|restart|reboot|shut ?down|"
    r"power|unpair)\b|\bturn (?:off )?(?:yourself|the panel)|\b(?:microphone|mic|stop listening)\b",
    re.IGNORECASE,
)
# Words commands are made of besides the ones in panel_commands.txt.
COMMAND_WORDS = set(
    "set turn switch dim brighten on off light lights lamp lamps fan percent bright temperature thermostat timer timers alarm alarms "
    "camera cameras settings minute minutes second seconds hour hours".split()
)
# Right as they are, whatever they sound like.
PLAIN_WORDS = set(
    "today tomorrow tonight morning afternoon evening week monday tuesday wednesday thursday friday saturday sunday iphone ipad mac android tv "
    "kitchen bedroom bathroom living room office hallway".split()
)
# A number is never guessed at. "two" and "four" stay out: "take me two settings".
_NUMBERS = set(
    "one three five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen "
    "twenty thirty forty fifty sixty seventy eighty ninety hundred half quarter".split()
)
_LIMIT = 0.3  # of a word's sounds may differ
_TWIN = 0.02
_VOWEL = "a"
_ALIKE = {frozenset(p) for p in ("bp", "td", "kg", "fv", "mn", "Ss", "SC", "TD", "Tt", "Tf", "Dd", "SZ", "bv", "wv", "Cs", "tC", "Jd", "JC", "Jz")}
_SPELL = [
    (r"^two$|^too$", "to"), (r"^kn|^gn", "n"), (r"^wr", "r"), (r"^wh", "w"), (r"mb$", "m"), (r"tch|ch", "C"), (r"tion|sion", "San"), (r"sh", "S"), (r"ph", "f"), (r"th", "T"),
    (r"igh", "a"), (r"augh|ough", "a"), (r"gh", ""), (r"ck|q", "k"), (r"dge|ge$", "J"), (r"ts$", "s"), (r"j", "J"), (r"x", "ks"), (r"c(?=[eiy])", "s"), (r"c", "k"),
    (r"(?<=[aeiou])s(?=e$)", "z"), (r"(?<=[aeou])w", ""), (r"(?<=[aeiou])h", ""), (r"(?<=[bdfgklmnprstvz])e$", ""), (r"[aeiouy]+", _VOWEL),
]


@lru_cache(4096)
def sounds(word: str) -> str:
    """Letters → a rough row of sounds; every vowel is the same one."""
    s = re.sub(r"[^a-z]", "", word.lower())  # "timer's" is "timers"
    for spelled, sound in _SPELL:
        s = re.sub(spelled, sound, s)
    return re.sub(r"(.)\1+", r"\1", s)


def _swap(a: str, b: str) -> float:
    return 0.0 if a == b else 0.2 if a in "sz" and b in "sz" else 0.5 if frozenset((a, b)) in _ALIKE else 1.0


@lru_cache(65536)
def difference(a: str, b: str) -> float:
    """0 = sounds the same, 1 = nothing alike."""
    x, y = sounds(a), sounds(b)
    if not x or not y:
        return 1.0
    row = [0.0]
    for q in y:
        row.append(row[-1] + (0.5 if q == _VOWEL else 1))
    for p in x:
        gone = 0.5 if p == _VOWEL else 1
        new = [row[0] + gone]
        for j, q in enumerate(y, 1):
            new.append(min(row[j] + gone, new[-1] + (0.5 if q == _VOWEL else 1), row[j - 1] + _swap(p, q)))
        row = new
    # Same sounds, other spelling ("paws", "pause"): a hint of difference, so the closer spelling wins.
    letters = sum(c not in b for c in a) + sum(c not in a for c in b)
    return row[-1] / max(len(x), len(y)) + 0.01 * letters


def clean(text: str) -> str:
    return " ".join(re.sub(r"[^\w' %:-]+", " ", WAKE.sub("", text).lower().replace("’", "'")).split())


def _corrections() -> dict[str, str]:
    lines = (line.split("=", 1) for line in (Path(__file__).parent / "misheard.txt").read_text(encoding="utf-8").splitlines() if "=" in line and line[0] != "#")
    return {clean(wrong): said.strip() for said, wrongs in lines for wrong in wrongs.split("|")}


# As written by speech recognition → what was said. Always a command of the panel.
CORRECTIONS = _corrections()


def readings(text: str, known: Iterable[str], trusted: Iterable[str] = ()) -> dict[str, float]:
    """What may have been said, likeliest first, with how far off each is; never `text` itself.

    `known`: words it may turn into. `trusted`: further words that are right as they are."""
    known = {w for w in known if len(w) > 1}
    sure = known | set(trusted)
    known -= _NUMBERS  # never guessed at: "volume town" isn't "volume ten"
    said = clean(text).split()
    if not said or len(said) > 12:
        return {}
    out: dict[str, float] = {}

    def nearest(word: str) -> list[tuple[float, str]]:
        near = sorted((d, w) for w in known if abs(len(w) - len(word)) < 5 and (d := difference(word, w)) <= _LIMIT)
        return near[:3]

    def add(words: list[str], cost: float) -> None:
        # every slot: the word itself, or what it sounds like. A word that is right may still be its twin: "of", "off".
        slots = [
            [(0.0, w), *((c, n) for c, n in nearest(w) if c <= (_TWIN if w in sure or w == "of" else _LIMIT) and n != w)]
            if w.replace("'", "").isalpha() and w not in _NUMBERS and (len(w) > 2 or w == "of") else [(0.0, w)]
            for w in words
        ]
        for pick in product(*slots):
            changed = [(c, n) for (c, n), w in zip(pick, words) if n != w]
            if len(changed) > max(1, len(words) // 2) or (len(words) == 1 and changed and changed[0][0] > 0.12):
                continue
            s = " ".join(w for _, w in pick)
            out[s] = min(out.get(s, 9), cost + sum(c for c, _ in changed))

    forms = [(said, 0.0)]
    # One word heard as two: "blue tooth", "set things". Joined only into a word it really sounds like.
    for i in range(len(said) - 1):
        for d, w in nearest(said[i] + said[i + 1]):
            if d <= 0.15 and not (said[i] in sure and said[i + 1] in sure):
                forms.append((said[:i] + [w] + said[i + 2:], d))
    for words, cost in forms[:6]:
        a, b = 0, len(words)
        while a < b - 1 and words[a] in _LEAD:
            a += 1
        while b > a + 1 and words[b - 1] in _TAIL:
            b -= 1
        for part in {(0, len(words)), (a, b)}:
            cut = words[part[0]:part[1]]
            add(cut, cost + 0.02 * (len(words) - len(cut)))
    out.pop(" ".join(said), None)
    return {s: out[s] for s in sorted(out, key=lambda s: (out[s], s))[:24]}


def best(text: str, known: Iterable[str], trusted: Iterable[str], accept: Callable[[str], bool]) -> str | None:
    """The likeliest reading `accept` takes. None when another one, made of nothing but known words, is clearly likelier."""
    # After "play" comes a title, and titles are made of anything.
    if re.match(r"(?:play|put on|listen to|shuffle)\b", clean(text)):
        return None
    if (said := CORRECTIONS.get(clean(text))) is not None:
        return said
    known = set(known)
    first = None
    for s, cost in readings(text, known, trusted).items():
        if first is None and all(w in known for w in s.split()):
            first = cost
        if first is not None and cost > first + 0.1:
            return None
        if not RISKY.search(s) and accept(s):
            return s
    return None


def only_command_words(text: str) -> bool:
    return all(w in COMMAND_WORDS or w in _NUMBERS or w.isdigit() or w in ("the", "my", "all", "in", "to", "two", "four") for w in text.lower().replace("%", " ").split())


def words_of(sentences: Iterable[str]) -> set[str]:
    return {w for s in sentences for w in re.findall(r"[a-z][a-z']+", s.lower())}
