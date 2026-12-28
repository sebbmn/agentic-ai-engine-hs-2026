"""Weather MCP server – exposes live weather tools via the Model Context Protocol.

Backed by the free, keyless Open-Meteo API:
  - Geocoding API: https://geocoding-api.open-meteo.com/v1/search
  - Forecast API:  https://api.open-meteo.com/v1/forecast

Runs as a standalone HTTP service (streamable HTTP transport), endpoint: /mcp

Run locally:
    python mcp_servers/weather/server.py          # → http://127.0.0.1:8001/mcp

Run in Docker:
    docker build -t weather-mcp mcp_servers/weather
    docker run -p 8001:8080 weather-mcp            # → http://localhost:8001/mcp
"""

from __future__ import annotations

import os

import httpx

_HOST = os.getenv("HOST", "127.0.0.1")
_PORT = int(os.getenv("PORT", "8001"))

# Support both mcp 2.x (MCPServer, installed in local .venv) and mcp 1.x (FastMCP).
try:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("weather")
    _RUN_KWARGS: dict = {"host": _HOST, "port": _PORT, "stateless_http": True}
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("weather", host=_HOST, port=_PORT, stateless_http=True)
    _RUN_KWARGS = {}

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT = 10.0

# WMO Weather interpretation codes (WW) returned by Open-Meteo.
WMO_WEATHER_CODES: dict[int, str] = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "depositing rime fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    56: "light freezing drizzle",
    57: "dense freezing drizzle",
    61: "slight rain",
    63: "moderate rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "heavy freezing rain",
    71: "slight snow fall",
    73: "moderate snow fall",
    75: "heavy snow fall",
    77: "snow grains",
    80: "slight rain showers",
    81: "moderate rain showers",
    82: "violent rain showers",
    85: "slight snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with slight hail",
    99: "thunderstorm with heavy hail",
}


def _describe_weather_code(code: int | None) -> str:
    if code is None:
        return "unknown"
    return WMO_WEATHER_CODES.get(code, f"weather code {code}")


def _geocode_city(client: httpx.Client, city: str) -> dict | None:
    """Resolve a city name to coordinates via Open-Meteo's geocoding API."""
    resp = client.get(
        GEOCODING_URL,
        params={"name": city, "count": 1, "language": "en", "format": "json"},
    )
    resp.raise_for_status()
    results = resp.json().get("results") or []
    return results[0] if results else None


@server.tool()
def get_current_weather(city: str) -> dict:
    """Get the current live weather for a city using the Open-Meteo API.

    Args:
        city: Name of the city, e.g. "Berlin" or "Zurich".

    Returns:
        Resolved location, weather condition, temperature (°C), humidity (%),
        wind speed (km/h), and observation timestamp.
    """
    city = city.strip()
    if not city:
        return {"status": "error", "message": "City name must not be empty."}

    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            place = _geocode_city(client, city)
            if not place:
                return {"status": "error", "message": f"City not found: {city}"}

            resp = client.get(
                FORECAST_URL,
                params={
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                    "timezone": "auto",
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:
        return {"status": "error", "message": f"Weather API request failed: {exc}"}

    current = data.get("current", {})
    return {
        "status": "ok",
        "city": place.get("name", city),
        "country": place.get("country", ""),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "condition": _describe_weather_code(current.get("weather_code")),
        "temperature_celsius": current.get("temperature_2m"),
        "relative_humidity_percent": current.get("relative_humidity_2m"),
        "wind_speed_kmh": current.get("wind_speed_10m"),
        "observed_at": current.get("time"),
        "source": "Open-Meteo",
    }


@server.tool()
def get_weather_forecast(city: str, days: int = 3) -> dict:
    """Get a multi-day weather forecast (1 to 7 days) for a city via Open-Meteo.

    Args:
        city: Name of the city, e.g. "Basel".
        days: Number of forecast days (clamped to 1..7, default 3).

    Returns:
        Resolved location and daily forecast entries (date, condition, min/max °C).
    """
    city = city.strip()
    if not city:
        return {"status": "error", "message": "City name must not be empty."}
    forecast_days = max(1, min(int(days), 7))

    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            place = _geocode_city(client, city)
            if not place:
                return {"status": "error", "message": f"City not found: {city}"}

            resp = client.get(
                FORECAST_URL,
                params={
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
                    "forecast_days": forecast_days,
                    "timezone": "auto",
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:
        return {"status": "error", "message": f"Weather API request failed: {exc}"}

    daily = data.get("daily", {})
    dates = daily.get("time", [])
    codes = daily.get("weather_code", [])
    t_max = daily.get("temperature_2m_max", [])
    t_min = daily.get("temperature_2m_min", [])
    precip = daily.get("precipitation_sum", [])

    entries = [
        {
            "date": dates[i],
            "condition": _describe_weather_code(codes[i] if i < len(codes) else None),
            "temp_min_celsius": t_min[i] if i < len(t_min) else None,
            "temp_max_celsius": t_max[i] if i < len(t_max) else None,
            "precipitation_mm": precip[i] if i < len(precip) else None,
        }
        for i in range(len(dates))
    ]
    return {
        "status": "ok",
        "city": place.get("name", city),
        "country": place.get("country", ""),
        "days": entries,
        "source": "Open-Meteo",
    }


if __name__ == "__main__":
    server.run(transport="streamable-http", **_RUN_KWARGS)
