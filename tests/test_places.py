"""Time and weather in other places: the question, the lookup, the answer, and whole questions through the agent.

Run: python -m pytest -q -p no:cacheprovider -o asyncio_mode=auto tests/test_places.py
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import re

import pytest

from custom_components.nebula import places
from custom_components.nebula.places import City, Place
from tests.test_hearing_agent import say  # noqa: F401 - the agent in a test Home Assistant


def test_the_place_is_found_in_the_question():
    for text, kind, place in (
        ("What is the time in Missouri?", "time", "missouri"), ("what is the time in Paris, France?", "time", "paris, france"),
        ("what's the time over in London right now", "time", "london"), ("what time is it on the west coast", "time", "the west coast"),
        ("what day is it in Sydney", "date", "sydney"), ("what's the weather like in Chicago, Illinois?", "weather", "chicago, illinois"),
        ("will it rain tomorrow in Seattle", "weather", "seattle"), ("how cold will it be in the morning in Denver", "weather", "denver"),
        ("will it be nice out for the game in Denver", "weather", "denver"), ("is it raining in Washington, D.C.", "weather", "washington, dc"),
        ("what's the weather for the next 3 days in Paris Texas", "weather", "paris texas"), ("Tokyo weather", "weather", "tokyo"),
        ("what's the average temperature in Tokyo", "other", "tokyo"),
    ):
        asked = places.parse(text)
        assert asked and (asked.kind, asked.place) == (kind, place), (text, asked)


def test_this_home_and_other_questions_are_left():
    for text in ("what time is it", "what's the time today?", "what's the weather", "will it rain tomorrow", "what's the weather on Friday",
                 "what's the weather in the morning", "is it gonna rain next week", "kitchen temperature", "what's the temperature in the living room",
                 "what's the weather at home", "what's the outside temperature", "nice weather today", "what's the temperature in celsius",
                 "who sang purple rain in Paris", "what time is the game in London", "remind me about the weather in Paris", "what's the weather in my area",
                 "what's the forecast for the week", "how's the weather looking for tomorrow"):
        assert places.parse(text) is None, (text, places.parse(text))


def test_the_list():
    assert len(places.KNOWN) > 270
    for name, place in places.KNOWN.items():
        assert place.cities, name
        for c in place.cities:
            assert ZoneInfo(c.zone) and -90 < c.lat < 90 and -180 <= c.lon <= 180, (name, c)
    # five continents and the rest by the names people use
    for name in ("europe", "asia", "africa", "australia", "north america", "south america", "antarctica", "oceania", "usa", "uk", "united states", "texas"):
        assert name in places.KNOWN, name
    assert places.KNOWN["georgia"].cities[0].name == "Atlanta"


def _town(name, admin1, country, cc, people, zone="America/Chicago"):
    return {"name": name, "admin1": admin1, "country": country, "country_code": cc, "population": people, "timezone": zone,
            "latitude": 1.0, "longitude": 2.0, "feature_code": "PPL"}


TOWNS = {
    "paris": [_town("Paris", "Île-de-France", "France", "FR", 2138551, "Europe/Paris"), _town("Paris", "Texas", "United States", "US", 24782)],
    "tokyo": [_town("Tokyo", "Tokyo", "Japan", "JP", 9733276, "Asia/Tokyo")],
    "chicago": [_town("Chicago", "Illinois", "United States", "US", 2696555)],
    "washington": [_town("Washington D.C.", "District of Columbia", "United States", "US", 689545, "America/New_York")],
    "new york": [_town("New York", "New York", "United States", "US", 8804190, "America/New_York")],
    "best": [_town("Best", "North Brabant", "Netherlands", "NL", 28617, "Europe/Amsterdam")],
}


async def _get(url, params):
    return {"results": TOWNS.get(params["name"], [])}


async def test_the_right_town():
    for text, name in (("time in Paris", "Paris, France"), ("time in Paris, Texas", "Paris, Texas"), ("time in paris texas", "Paris, Texas"),
                       ("time in Chicago Illinois", "Chicago, Illinois"), ("time in Washington DC", "Washington, D.C."),
                       ("time in Washington, D.C.", "Washington, D.C."), ("time in NYC", "New York"), ("time in the UK", "United Kingdom"),
                       ("tokyo weather", "Tokyo, Japan")):
        found = await places.find(places.parse(text), _get)
        assert found and found.name == name and (found.town == name or len(found.cities) > 1), (text, found)
    assert await places.find(places.parse("time in Atlantis"), _get) is None
    assert await places.find(places.Asked("weather", "best", False), _get) is None


HOME = datetime(2026, 12, 30, 16, 30, tzinfo=ZoneInfo("America/New_York"))


def _time(name):
    place = places.KNOWN[name]
    return places.tell_time(place, [HOME.astimezone(ZoneInfo(c.zone)) for c in place.cities], HOME.date())


def test_the_time():
    assert _time("missouri") == "It's 3:30 PM in Missouri."
    assert _time("texas") == "It's 3:30 PM in Dallas and Houston and 2:30 PM in El Paso."
    assert _time("japan") == "It's 6:30 AM on Thursday in Japan."
    assert _time("uk") == "It's 9:30 PM in the United Kingdom."
    assert _time("europe") == "It's 9:30 PM in London, 10:30 PM in Paris and Rome and 11:30 PM in Athens."
    assert _time("australia") == "It's Thursday there: 8:30 AM in Sydney, 7:30 AM in Brisbane, 8:00 AM in Adelaide and 5:30 AM in Perth."
    dc = Place("Washington, D.C.", (City("Washington", 1, 2, "America/New_York"),))
    assert places.tell_time(dc, [HOME], HOME.date()) == "It's 4:30 PM in Washington, D.C."
    place = places.KNOWN["japan"]
    assert places.tell_date(place, [HOME.astimezone(ZoneInfo("Asia/Tokyo"))] * 2) == "It's Thursday, December 31, in Japan."


def _sky(code, temp, p=20, day=1):
    days = [(date(2026, 12, 30) + timedelta(days=i)).isoformat() for i in range(8)]
    return {"current": {"temperature_2m": temp, "weather_code": code, "is_day": day},
            "daily": {"time": days, "weather_code": [code] * 8, "temperature_2m_max": [temp + 5] * 8, "temperature_2m_min": [temp - 5] * 8,
                      "precipitation_probability_max": [p] * 8}}


async def _weather(text, place, *skies):
    async def get(url, params):
        assert params["latitude"].count(",") == len(place.cities) - 1
        return list(skies) if len(skies) > 1 else skies[0]
    return places.tell_weather(text, place, await places.weather(place, True, get))


async def test_the_weather():
    tokyo = Place("Tokyo, Japan", (City("Tokyo", 1, 2, "Asia/Tokyo"),))
    assert await _weather("what's the weather in tokyo", tokyo, _sky(0, 36.8, day=0)) == (
        "It's 37° and clear in Tokyo, Japan. Today's high is 42°, and the low is 32°.", None)
    assert (await _weather("is it raining in tokyo", tokyo, _sky(63, 50)))[0].startswith("Yes, it's 50° and rainy in Tokyo, Japan.")
    assert (await _weather("is it snowing in tokyo", tokyo, _sky(3, 50)))[0].startswith("No, it's 50° and cloudy in Tokyo, Japan.")
    assert await _weather("what's the weather tomorrow in tokyo", tokyo, _sky(63, 50)) == (
        "In Tokyo, Japan, tomorrow looks rainy, with a high of 55° and a low of 45°.", 1)
    assert await _weather("will it rain in tokyo tomorrow", tokyo, _sky(63, 50, 80)) == (
        "Yes, there's an 80% chance of rain tomorrow in Tokyo, Japan. It looks rainy, with a high of 55° and a low of 45°.", 1)
    georgia = places.KNOWN["georgia"]
    assert (await _weather("weather in georgia", georgia, _sky(2, 60)))[0].startswith("It's 60° and partly cloudy in Atlanta, Georgia.")
    texas, skies = places.KNOWN["texas"], (_sky(0, 60, 0), _sky(3, 70, 10), _sky(71, 30, 90))
    assert await _weather("weather in texas", texas, *skies) == (
        "Right now it's 60° and sunny in Dallas, 70° and cloudy in Houston and 30° and snowy in El Paso.", None)
    assert await _weather("will it rain in texas tomorrow", texas, *skies) == (
        "Tomorrow, the chance of rain is 0% in Dallas, 10% in Houston and 90% in El Paso.", 1)
    assert (await _weather("weather in texas tomorrow", texas, *skies))[0].startswith("Tomorrow looks sunny in Dallas, with a high of 65°, ")


@pytest.fixture
def service(aioclient_mock):
    for name, towns in TOWNS.items():
        aioclient_mock.get(re.compile(rf"geocoding-api.*name={name.replace(' ', '(%20|\\+)')}(&|$)"), json={"results": towns})
    aioclient_mock.get(re.compile("geocoding-api"), json={})
    aioclient_mock.get(re.compile("api.open-meteo.com/v1/forecast"), json=_sky(3, 41))
    return aioclient_mock


async def test_through_the_agent(hass, say, service):  # noqa: F811
    await hass.config.async_set_time_zone("America/New_York")
    hass.states.async_set("weather.home", "sunny", {"temperature": 70})
    hass.states.async_set("zone.chicago", "0", {"friendly_name": "Grandma"})
    there = datetime.now(ZoneInfo("Europe/Paris"))
    said, _, web = await say("Hey Nebula, what is the time in Paris, France?")
    assert said.endswith("in Paris, France.") and re.search(rf"\b{there.hour % 12 or 12}:", said) and not web, said
    said, _, web = await say("Hey Nebula, what's the weather like in Chicago, Illinois?")
    assert said.startswith("It's 41° and cloudy in Chicago, Illinois.") and not web, said
    assert (await say("what time is it in Atlantis"))[0] == "I couldn't find a place called Atlantis."
    # nothing about this home goes out, and its own answers stay
    before = service.call_count
    for text in ("what's the temperature in the kitchen", "what's the temperature in Kitchen", "what's the weather at Grandma", "what time is it"):
        assert "place called" not in (await say(text))[0], text
    assert service.call_count == before


async def test_the_service_is_down(hass, say, aioclient_mock):  # noqa: F811
    aioclient_mock.get(re.compile("open-meteo"), exc=TimeoutError())
    assert (await say("what's the weather in Tokyo"))[0] == "I couldn't look up Tokyo right now."
    assert (await say("what time is it in Texas"))[0].startswith("It's ")  # known here
