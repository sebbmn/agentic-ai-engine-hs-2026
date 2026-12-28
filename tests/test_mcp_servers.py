"""Unit tests for the Weather (Open-Meteo) and Wikipedia MCP server tools."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

ROOT = Path(__file__).resolve().parent.parent


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


weather_mcp = _load_module("weather_mcp_server", "mcp_servers/weather/server.py")
wikipedia_mcp = _load_module("wikipedia_mcp_server", "mcp_servers/wikipedia/server.py")


def _mock_response(payload: dict, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_weather_current_open_meteo():
    geo_resp = _mock_response(
        {"results": [{"name": "Zurich", "country": "Switzerland", "latitude": 47.37, "longitude": 8.54}]}
    )
    forecast_resp = _mock_response(
        {
            "current": {
                "temperature_2m": 18.4,
                "relative_humidity_2m": 55,
                "wind_speed_10m": 11.2,
                "weather_code": 2,
                "time": "2026-12-28T13:00",
            }
        }
    )

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.side_effect = [geo_resp, forecast_resp]

    with patch.object(weather_mcp.httpx, "Client", return_value=mock_client):
        result = weather_mcp.get_current_weather("Zurich")

    assert result["status"] == "ok"
    assert result["city"] == "Zurich"
    assert result["country"] == "Switzerland"
    assert result["condition"] == "partly cloudy"
    assert result["temperature_celsius"] == 18.4
    assert result["source"] == "Open-Meteo"


def test_weather_forecast_open_meteo():
    geo_resp = _mock_response(
        {"results": [{"name": "Basel", "country": "Switzerland", "latitude": 47.56, "longitude": 7.59}]}
    )
    forecast_resp = _mock_response(
        {
            "daily": {
                "time": ["2026-12-28", "2026-12-29"],
                "weather_code": [0, 61],
                "temperature_2m_max": [7.0, 5.5],
                "temperature_2m_min": [1.0, 0.5],
                "precipitation_sum": [0.0, 4.2],
            }
        }
    )

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.side_effect = [geo_resp, forecast_resp]

    with patch.object(weather_mcp.httpx, "Client", return_value=mock_client):
        result = weather_mcp.get_weather_forecast("Basel", days=2)

    assert result["status"] == "ok"
    assert len(result["days"]) == 2
    assert result["days"][0]["condition"] == "clear sky"
    assert result["days"][1]["condition"] == "slight rain"


def test_weather_city_not_found_and_empty():
    assert weather_mcp.get_current_weather("   ")["status"] == "error"

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = _mock_response({"results": []})
    with patch.object(weather_mcp.httpx, "Client", return_value=mock_client):
        result = weather_mcp.get_current_weather("AtlantisXYZ")
    assert result["status"] == "error"


def test_wikipedia_search_and_summary():
    search_resp = _mock_response(
        {
            "query": {
                "search": [
                    {
                        "title": "Model Context Protocol",
                        "snippet": "An <span class='searchmatch'>open standard</span> for AI tools.",
                    }
                ]
            }
        }
    )
    summary_resp = _mock_response(
        {
            "title": "Model Context Protocol",
            "description": "Open standard for connecting AI models to external tools",
            "extract": "Model Context Protocol (MCP) standardizes tool and context access.",
            "content_urls": {
                "desktop": {"page": "https://en.wikipedia.org/wiki/Model_Context_Protocol"}
            },
        }
    )

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.side_effect = [search_resp, summary_resp]

    with patch.object(wikipedia_mcp.httpx, "Client", return_value=mock_client):
        search = wikipedia_mcp.search_wikipedia("Model Context Protocol")
        summary = wikipedia_mcp.get_wikipedia_summary("Model Context Protocol")

    assert search["status"] == "ok"
    assert search["results"][0]["snippet"] == "An open standard for AI tools."
    assert summary["status"] == "ok"
    assert "Model Context Protocol" in summary["extract"]


def test_wikipedia_404_and_http_error():
    not_found = _mock_response({}, status_code=404)
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = not_found

    with patch.object(wikipedia_mcp.httpx, "Client", return_value=mock_client):
        res = wikipedia_mcp.get_wikipedia_summary("NonExistentArticle12345")
    assert res["status"] == "not_found"

    mock_client.get.side_effect = httpx.ConnectError("offline")
    with patch.object(wikipedia_mcp.httpx, "Client", return_value=mock_client):
        err = wikipedia_mcp.search_wikipedia("FastAPI")
    assert err["status"] == "error"
