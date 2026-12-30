"""Misheard sentences: which ones are put right, and which must be left alone. python3 tests/test_hearing.py"""

import importlib.util
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "nebula"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


hearing, router = _load("hearing"), _load("router")
KNOWN = hearing.COMMAND_WORDS | hearing.words_of(e for c in router.PANEL_COMMANDS for e in c.examples("say"))
AS_IS = hearing.PLAIN_WORDS | hearing.words_of(e for c in router.PANEL_COMMANDS for e in c.examples("not"))


def _meant(text):
    said = hearing.clean(text)
    return said if router.is_said_at_panel(said) else hearing.best(text, KNOWN, AS_IS, router.is_said_at_panel)


RIGHT = {
    "And nebula open settings.": "open settings",  # 28 December 2026, on the panel
    "Um. Hey Nebula. Hey Nebula, pause.": "pause",
    "A nebular, next song": "next song",
    "open sittings": "open settings",
    "open setting": "open settings",
    "so um open settings": "open settings",
    "take me two settings": "take me to settings",
    "open wife i settings": "open wifi settings",
    "open the whether": "open the weather",
    "paws": "pause",
    "paws the music": "pause the music",
    "skip this son": "skip this song",
    "next sung": "next song",
    "turn of the music": "turn off the music",
    "turn it app": "turn it up",
    "volume app": "volume up",
    "turn the bass app": "turn the bass up",
    "lower the volumn": "lower the volume",
    "set the equalizer to rack": "set the equalizer to rock",
    "turn on comment": "turn on comet",
    "go hum": "go home",
    "said a timer for ten minutes": "set a timer for ten minutes",
    "said a timer for fifty minutes": "set a timer for fifty minutes",
}
LEAVE = """turn on the fan|turn on the heat|stop the bus|play sad songs|play paws|play radiohead|who sings hallelujah|connect to my iphone
what is the wife of a king called|who is seth rogen|what does open source mean|how do you spell present|what's the weather tomorrow
turn on the kitchen lights|lock the front door|open the garage|open the door|set the thermostat to 70|what time does the store close
tell me a joke|what is a comet|what's the capital of france|thank you|good night|what day is christmas|call my mom|turn off the tv
who won the game|skip school|pass the salt|go to bed|go to school|open a bank account|what's on my calendar|is the front door locked
make it bigger|what's a good movie|is water wet|let's go home|show me the money|raise the blinds|what's the score|start the car
stop the washer|pause the vacuum|less is more|more please|shut the door|be quiet|mute swan|how loud is a jet|what model is my car
jazz festival|update my resume|network marketing|repeat after me|who's home|love everyone|what is nebula|the nebula hub is slow
restart the panels|for get my phone|mute the mick|un lock the front door|power of""".replace("\n", "|").split("|")


def test_misheard_commands_are_put_right():
    assert {t: _meant(t) for t in RIGHT} == RIGHT


def test_everything_else_is_left_alone():
    assert {t: m for t in LEAVE if (m := _meant(t)) is not None} == {}


def test_what_the_list_says_to_leave_is_left():
    wrong = {}
    for c in router.PANEL_COMMANDS:
        for t in c.examples("not"):
            if not router.is_said_at_panel(t) and (m := _meant(t)) is not None:
                wrong[t] = m
    assert wrong == {}


def test_the_list_of_corrections():
    wrong = {}
    for heard, said in hearing.CORRECTIONS.items():
        # a command of the panel, nothing risky, no number, and not something that already means something itself
        if not router.is_said_at_panel(said) or hearing.RISKY.search(said) or re.search(r"\d", said) or router.is_said_at_panel(heard):
            wrong[heard] = said
        elif _meant(f"Hey Nebula, {heard}.") not in (said, heard):
            wrong[heard] = _meant(heard)
    assert wrong == {}
    assert _meant("volume town") == "volume down"  # was "volume ten"


def test_every_command_survives_the_wake_word():
    for c in router.PANEL_COMMANDS:
        for t in c.examples("say"):
            assert hearing.clean(f"And nebula {t}") == hearing.clean(t)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    print(f"{len(RIGHT)} put right, {len(LEAVE)} left alone")
