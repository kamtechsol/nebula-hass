"""The checklist's "Test voice": Nebula says a short phrase, then has to understand it itself.

"A speech engine is chosen" doesn't mean it works or is quick enough. The phrase is made up, so nothing of the home's is
sent to a cloud speech engine, and nothing is played out loud.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import time
from typing import Any
import wave

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PHRASE = "What time is it in the kitchen?"
SLOW = 5  # seconds from the end of the sentence to the text; more feels broken
_TIMEOUT = 40
_KEY = "_voice_test"


def last_result(hass: HomeAssistant, engine: str) -> dict[str, Any] | None:
    """What the last test of this engine found, or None. Forgotten when Home Assistant restarts."""
    found = hass.data.get(DOMAIN, {}).get(_KEY)
    return found if found and found["engine"] == engine else None


def understood(heard: str, language: str) -> bool:
    """Most of the words came back. The phrase is English, so in another language any words will do."""
    words = lambda s: set(re.findall(r"\w+", s.lower()))  # noqa: E731
    if not language.lower().startswith("en"):
        return bool(words(heard))
    return len(words(PHRASE) & words(heard)) >= len(words(PHRASE)) / 2


async def async_test(hass: HomeAssistant, pipeline) -> str | None:
    """Run the test and keep its result for the checklist. Returns why it couldn't run at all, or None."""
    from homeassistant.components import tts

    voice = pipeline.tts_engine or tts.async_default_engine(hass)
    if voice is None:
        return "There's no voice installed to test with. Try it by talking to a panel."
    try:
        async with asyncio.timeout(_TIMEOUT):
            pcm = await _speak(hass, voice, pipeline)
    except Exception:  # noqa: BLE001 - any voice engine, any failure
        _LOGGER.warning("Nebula: voice test couldn't make its phrase with %s", voice, exc_info=True)
        return "The voice engine didn't answer, so speech recognition couldn't be tested."

    heard, started = "", time.monotonic()
    try:
        async with asyncio.timeout(_TIMEOUT):
            heard = await _listen(hass, pipeline, pcm)
    except Exception:  # noqa: BLE001 - reported on the checklist
        _LOGGER.warning("Nebula: voice test failed with %s", pipeline.stt_engine, exc_info=True)
    hass.data.setdefault(DOMAIN, {})[_KEY] = {
        "engine": pipeline.stt_engine,
        "heard": heard,
        "seconds": round(time.monotonic() - started, 1),
        "ok": understood(heard, pipeline.stt_language or pipeline.language),
    }
    return None


async def _speak(hass: HomeAssistant, engine: str, pipeline) -> bytes:
    from homeassistant.components import tts

    options = {
        tts.ATTR_PREFERRED_FORMAT: "wav",
        tts.ATTR_PREFERRED_SAMPLE_RATE: 16000,
        tts.ATTR_PREFERRED_SAMPLE_CHANNELS: 1,
        tts.ATTR_PREFERRED_SAMPLE_BYTES: 2,
    }
    if pipeline.tts_voice:
        options[tts.ATTR_VOICE] = pipeline.tts_voice
    stream = tts.async_create_stream(hass, engine, pipeline.tts_language, options)
    stream.async_set_message(PHRASE)
    data = b"".join([chunk async for chunk in stream.async_stream_result()])
    with wave.open(io.BytesIO(data)) as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError(f"unexpected sound format {wav.getparams()}")
    pcm = data[data.index(b"data") + 8 :]  # a streamed wav doesn't know its own length, so don't ask it
    if not pcm:
        raise ValueError("no sound")
    quiet = bytes(16000)  # half a second on both sides, like a person
    return quiet + pcm + quiet


async def _listen(hass: HomeAssistant, pipeline, pcm: bytes) -> str:
    from homeassistant.components import stt

    engine = stt.async_get_speech_to_text_engine(hass, pipeline.stt_engine)
    if engine is None:
        raise ValueError("speech engine is gone")

    async def sound():
        for at in range(0, len(pcm), 3200):
            yield pcm[at : at + 3200]

    process = getattr(engine, "internal_async_process_audio_stream", None) or engine.async_process_audio_stream
    result = await process(
        stt.SpeechMetadata(
            language=pipeline.stt_language or pipeline.language,
            format=stt.AudioFormats.WAV,
            codec=stt.AudioCodecs.PCM,
            bit_rate=stt.AudioBitRates.BITRATE_16,
            sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
            channel=stt.AudioChannels.CHANNEL_MONO,
        ),
        sound(),
    )
    if result.result is not stt.SpeechResultState.SUCCESS:
        raise ValueError(f"speech engine said {result.result}")
    return (result.text or "").strip()
