"""Current time and weather. No AI model involved — time comes from this
computer's clock, weather comes from Open-Meteo (free, no API key, no
signup — see https://open-meteo.com). Nothing here costs money.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

import data  # importing this ensures .env has been read into os.environ

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather codes -> plain English (https://open-meteo.com/en/docs, subset
# covering the common cases; anything else falls back to "conditions code N").
WEATHER_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "heavy rain showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail",
}


class WeatherError(Exception):
    pass


def _get_json(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(full, headers={"User-Agent": "JARVIS/0.1"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise WeatherError("Can't reach the weather service right now.") from e


def get_weather() -> dict:
    city = os.environ.get("JARVIS_CITY", "").strip()
    if not city:
        raise WeatherError(
            "No city set — add JARVIS_CITY=YourCity to .env to turn on weather.")

    geo = _get_json(GEOCODE_URL, {"name": city, "count": 1})
    results = geo.get("results") or []
    if not results:
        raise WeatherError(f"Can't find a place called \"{city}\" — check the spelling in .env.")
    place = results[0]
    lat, lon = place["latitude"], place["longitude"]
    place_name = place.get("name", city)

    forecast = _get_json(FORECAST_URL, {
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,weather_code,relative_humidity_2m,wind_speed_10m",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
    })
    current = forecast.get("current")
    if not current:
        raise WeatherError("Weather service didn't return anything usable.")

    code = current.get("weather_code")
    description = WEATHER_CODES.get(code, f"conditions code {code}")

    return {
        "place": place_name,
        "temperature_f": current.get("temperature_2m"),
        "description": description,
        "humidity_pct": current.get("relative_humidity_2m"),
        "wind_mph": current.get("wind_speed_10m"),
    }
