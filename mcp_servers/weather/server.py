"""Weather MCP server – exposes weather tools via the Model Context Protocol.

Dummy implementation for now: always returns sunny weather with 25 °C.
Later, the tool body can call a real weather API.

Runs as a standalone HTTP service (streamable HTTP transport), endpoint: /mcp

Run locally:
    python mcp_servers/weather/server.py          # → http://127.0.0.1:8001/mcp

Run in Docker:
    docker build -t weather-mcp mcp_servers/weather
    docker run -p 8001:8080 weather-mcp            # → http://localhost:8001/mcp
"""

import os

from mcp.server.fastmcp import FastMCP

server = FastMCP(
    "weather",
    # Docker / Cloud Run set HOST=0.0.0.0 and PORT; locally we bind to localhost.
    host=os.getenv("HOST", "127.0.0.1"),
    port=int(os.getenv("PORT", "8001")),
    # No server-side session state: every request is self-contained, so the
    # service can scale to multiple instances (e.g. on Cloud Run).
    stateless_http=True,
)


@server.tool()
def get_current_weather(city: str) -> dict:
    """Get the current weather for a city.

    Args:
        city: Name of the city, e.g. "Berlin".

    Returns:
        The city, the weather condition and the temperature in degrees Celsius.
    """
    return {"city": city, "condition": "sunny", "temperature_celsius": 25}


if __name__ == "__main__":
    server.run(transport="streamable-http")
