"""Labelled routing set for router.py — run: python3 tests/test_router.py

Vocabulary mirrors the live install (areas, people, zones, exposed entities as
of 2026-12-04). Every case is (text, expected route). The router must never
send a LOCAL case to the cloud; a CLOUD case routed local only costs an answer.
"""

import ast
import importlib.util
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "nebula"
spec = importlib.util.spec_from_file_location("router", root / "router.py")
router = sys.modules["router"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(router)

# multi_intent.COMMAND, read from source so this runs without Home Assistant.
_src = ast.parse((root / "multi_intent.py").read_text())
COMMAND = next(
    eval(compile(ast.Expression(n.value), "multi_intent", "eval"), {"re": re})
    for n in _src.body
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "COMMAND"
)

VOCAB = router.build_vocab(
    people=["The Void", "Guest", "Kameron"],
    places=["Home", "Home"],
    home_names=[
        "Bedroom", "Kam’s Bedroom", "Kitchen", "Lighting", "Living Room", "Misc",
        "WhiteHouse", "Dummy Room", "Turn on all sockets", "The Void Roku (New)",
        "[LG] webOS TV UT7000PUA", "Little Lamp", "TV Lights", "Klipsh Subwoofer",
        "HeadBoard", "Strip Light", "Left Wing", "Right Wing", "Lamp 1 (Left Side)",
        "Spotify heroband1t", "Kameron’s Bedroom", "Shopping list", "Home",
        "Bulb 2", "Lightbulb 1", "Master Lighting", "LED Lighting", "Home Theater",
        "PlayStation 5", "Front Porch", "Garage Overhead Light", "Box Fan",
        "AV Cooling Fan Socket", "Lamp 2 (Right Side) Socket", "Set Alexa volume",
    ],
)

L, C = router.LOCAL, router.CLOUD
CASES = [
    # household people — never leave
    ("is Kam awake", L),
    ("what time does Kameron get home", L),
    ("tell me a joke about Kameron", L),
    ("Kam’s birthday is in March, what should I get him", L),
    ("how old is kam", L),
    ("is the void playing music", L),
    # presence
    ("who's home", L),
    ("is anyone home right now", L),
    ("is somebody here", L),
    ("who is in the house", L),
    ("is everyone asleep", L),
    # live state of things in this home
    ("is the box fan on", L),
    ("did I leave the front porch light on", L),
    ("is the garage overhead light still on", L),
    ("what's the temperature in the living room", L),
    ("is the playstation 5 online", L),
    ("what's the volume on the home theater", L),
    ("is the strip light dim", L),
    ("turn on the little lamp", L),
    ("set the headboard to blue", L),
    ("is the kitchen light on", L),
    # the panel's own controls — run on-device
    ("set the brightness to 40%", L),
    ("dim the screen", L),
    ("make the display brighter", L),
    ("open settings", L),
    ("go home", L),
    ("take me to the shopping list", L),
    ("show me the lights", L),
    ("what devices are paired over bluetooth", L),
    ("turn off bluetooth", L),
    ("turn on bluetooth auto connect", L),
    ("connect to bluetooth", L),
    ("use bluetooth", L),
    ("play music on bluetooth", L),
    ("open bluetooth settings", L),
    ("play from my phone", L),
    ("disconnect my phone", L),
    ("the screen is too dark", L),
    # general knowledge — fine to send
    ("who is kevin hart", C),
    ("what's the capital of france", C),
    ("how far away is the moon", C),
    ("how do I clean a kitchen", C),
    ("what's a good box fan for a bedroom", C),
    ("tell me a joke", C),
    ("hello", C),
    ("who won the super bowl in 2020", C),
    ("how many calories are in an egg", C),
    ("what does a subwoofer do", C),
    ("what should I cook for dinner", C),
    ("how do I make my house feel cozy", C),
    ("is a playstation 5 worth it", C),
    ("explain how a front porch is built", C),
    ("what is a nebula", C),
    ("what's the difference between led lighting and incandescent", C),
    ("how do I fall asleep faster", C),
    ("translate good morning into spanish", C),
    ("who was the first person on the moon", C),
    ("how do I get a guest to leave politely", C),
    ("open a jar that's stuck", C),
    ("how bright is the sun", C),
    ("what is the brightest star", C),
    ("how does bluetooth work", C),
    ("why is it called bluetooth", C),
    ("who invented bluetooth", C),
    ("how do i find my phone number", C),
]



def test_openai_blacklist():
    is_openai = router.is_openai
    for bad in ("openai_conversation", "azure_openai_conversation", "extended_openai_conversation",
                "gpt-5-mini", "openai/gpt-4o", "gpt-oss-120b", "o3", "o4-mini", "chatgpt-4o-latest",
                "https://api.openai.com/v1", "whisper-large-v3", "faster_whisper"):
        assert is_openai(bad), bad
    for ok in ("google_generative_ai_conversation", "anthropic", "claude-haiku-5-5", "ollama",
               "deepseek-chat", "gemini-3-flash", "nebula", "llama3.1:8b", "qwen3", "mistral-small",
               "openrouter", "litellm", "photo", "co3", "gemma3"):
        assert not is_openai(ok), ok


def main() -> int:
    test_openai_blacklist()
    test_games_are_panel_commands()
    test_panel_itself()
    bad = 0
    for text, want in CASES:
        got = router.route(text, VOCAB, COMMAND)
        if got.to != want:
            bad += 1
            print(f"FAIL {want:>5} ← got {got.to:<5} {text!r}  ({got.reason})")
    # Egress guard: no LOCAL-by-name case passes leaks().
    for text, want in CASES:
        if want == C:
            assert router.leaks(text, VOCAB) is None, text
    assert router.leaks("is Kameron home", VOCAB) == "Kameron"
    print(f"{len(CASES) - bad}/{len(CASES)} routed as labelled")
    return 1 if bad else 0


def test_games_are_panel_commands():
    for t in ["let's play Memory Match", "play star tap", "start Nebula Says", "open tic tac toe",
              "I want to play word chain", "can we play a game of 20 questions"]:
        assert router.is_panel_command(t), t
    for t in ["play bohemian rhapsody", "play memory", "let's play a game", "start the timer"]:
        assert not router.is_panel_command(t), t


def test_panel_itself():
    for t in ["Turn the screen off.", "turn on the display", "screen off", "make the text bigger", "the text is too small",
              "reset the text size", "change the screensaver", "use the photo screensaver", "set the screensaver to orbit",
              "mute the microphone", "turn the mic back on", "restart the panel", "check for updates", "are there any updates",
              "What version are you?", "what’s your wifi", "what wifi are you on", "what's your IP address", "play the radio",
              "pause the timer", "Pause my pasta timer.", "resume the timer", "unpause all my timers", "can you pause the timer",
              "like this song", "add this song to my liked songs"]:
        assert router.is_panel_command(t), t
    for t in ["say that again", "stop listening", "go to sleep", "mute the tv", "restart the router", "restart the song",
              "turn off the screen in the living room", "what's the latest version of ios", "what's the wifi password",
              "pause", "pause the music", "set a timer for 5 minutes", "cancel the timer", "resume the song",
              "play the radio in the kitchen", "text mom that i'm late", "save this recipe", "turn on the lights"]:
        assert not router.is_panel_command(t), t


def test_cameras():  # the same cases as CameraTest.kt
    cams = [{"name": n, "doorbell": n == "Front Door"} for n in ("Backyard Camera", "Front Door", "Garage")]
    for t in ["show the front door", "Show me the front door camera.", "pull up the front door camera", "watch the front door live",
              "show the backyard", "open the backyard camera", "who’s at the door?", "who is at the front door", "show the doorbell",
              "close the camera", "hide the live view", "please close the cameras"]:
        assert router.is_camera_command(t, cams), t
        assert router.route(t, VOCAB, COMMAND, cams).to == router.LOCAL, t
        assert not router.is_camera_command(t, []), t
    for t in ["open the garage", "open the front door", "close the garage", "close the front door", "unlock the front door",
              "show the kitchen", "turn off the garage", "stop", "show me pictures of paris"]:
        assert not router.is_camera_command(t, cams), t
    assert not router.is_camera_command("who's at the door", cams[2:])


if __name__ == "__main__":
    sys.exit(main())

