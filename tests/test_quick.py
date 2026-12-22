"""quick.py: coins, dice, numbers and sun times, no Home Assistant needed — run: python3 tests/test_quick.py"""
from collections import Counter
from datetime import datetime, timedelta, timezone
import importlib.util, pathlib, re

root = pathlib.Path(__file__).resolve().parents[1] / "custom_components/nebula"
spec = importlib.util.spec_from_file_location("quick", root / "quick.py")
quick = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quick)

TZ = timezone(timedelta(hours=-5))
NOON = datetime(2026, 12, 22, 12, 0, tzinfo=TZ)
def sun(name, day):  # a minute later each day
    h, m = (7, 17) if name == "sunrise" else (16, 32)
    return datetime(day.year, day.month, day.day, h, m + day.day - 22, tzinfo=TZ)
def ask(t, now=NOON, **k): return quick.answer(t, now, sun, **k)
low, high = lambda n: 0, lambda n: n - 1

for t in ["Flip a coin.", "toss a coin", "heads or tails?", "can you flip a coin for me", "flip a coin please"]:
    assert ask(t, pick=low) == "Tails." and ask(t, pick=high) == "Heads.", t
assert ask("flip 3 coins", pick=high) == "All 3 came up heads."
assert ask("flip fifty coins") == "I can flip up to 10 coins at a time."
for t in ["roll a die", "Roll a dice.", "role a dye", "roll the die", "throw a die", "roll one die"]:
    assert ask(t, pick=high) == "You rolled a 6.", (t, ask(t, pick=high))
for t in ["roll the dice", "roll dice", "roll two dice", "roll 2 dice", "roll a pair of dice", "roll 2d6"]:
    assert ask(t, pick=high) == "You rolled 6 and 6. That's 12.", (t, ask(t, pick=high))
for t in ["roll a d20", "roll a 20-sided die", "roll a twenty sided die", "roll d20"]:
    assert ask(t, pick=high) == "You rolled a 20.", (t, ask(t, pick=high))
assert ask("roll a d8", pick=high) == "You rolled an 8."
assert ask("roll three dice", pick=low) == "You rolled 1, 1 and 1. That's 3."
assert ask("roll 500 dice") == "I can roll up to 10 dice at a time."
for t, a, b in [("pick a number between 1 and 10", "1.", "10."), ("pick a number", "1.", "10."),
                ("give me a random number from one to a hundred", "1.", "100."), ("choose a number between 5 and 1,000", "5.", "1,000."),
                ("pick a number between 10 and 1", "1.", "10."), ("random number between twenty five and fifty", "25.", "50.")]:
    assert (ask(t, pick=low), ask(t, pick=high)) == (a, b), (t, ask(t, pick=low), ask(t, pick=high))
# The real generator reaches every side and stays in range.
assert set(Counter(ask("roll a die") for _ in range(2000))) == {f"You rolled a {i}." for i in range(1, 7)}

for t in ["when is sunset", "What time is sunset?", "when's sunset tonight", "what time does the sun set", "when does the sun go down",
          "when will the sun set today", "what time is the sunset", "when is sundown"]:
    assert ask(t) == "Sunset is at 4:32 PM, in about 4 hours and 32 minutes.", (t, ask(t))
for t in ["when is sunrise", "what time did the sun rise", "when does the sun come up"]:
    assert ask(t) == "The sun rose at 7:17 AM today. Tomorrow it rises at 7:18 AM.", (t, ask(t))
for t in ["when is sunrise tomorrow", "what time is tomorrow's sunrise", "when does the sun rise tomorrow morning"]:
    assert ask(t) == "Tomorrow's sunrise is at 7:18 AM.", (t, ask(t))
assert ask("how long until sunset") == "About 4 hours and 32 minutes. Sunset is at 4:32 PM."
assert ask("how long until sunrise", NOON.replace(hour=22)) == "About 9 hours and 18 minutes. Tomorrow's sunrise is at 7:18 AM."
assert ask("when is sunset", NOON.replace(hour=20)) == "The sun set at 4:32 PM today. Tomorrow it sets at 4:33 PM."
assert quick.answer("when is sunset", NOON, lambda *_: None) == "There's no sunset here today."

for t in ["turn on the porch light at sunset", "when is sunset in paris", "play sunset boulevard", "play heads or tails", "what is a sunset",
          "roll down the blinds", "roll up the garage", "flip the switch", "what's the number of the plumber", "pick a song", "flip a table",
          "what's my phone number", "roll the credits", "how do i flip a coin", "coin", "when is the sun", "set a timer for sunset", "roll a joint",
          "pick a number between cat and dog", "what is a die", "how long until christmas", "set the lights to sunrise", "good morning"]:
    assert ask(t) is None, (t, ask(t))
print("quick answers ok")
