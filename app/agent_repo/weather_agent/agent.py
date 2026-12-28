"""Weather agent – answers weather questions using tools from the weather MCP server."""

from google.adk.agents import LlmAgent
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams

from app import config
from app.agent_repo.weather_agent.prompt import WEATHER_AGENT_INSTRUCTION


# MCP client: connects to the remote weather MCP server over HTTP, lists its
# tools and exposes them to the agent as regular ADK tools.
weather_mcp_toolset = McpToolset(
    connection_params=StreamableHTTPConnectionParams(url=config.WEATHER_MCP_URL),
)


weather_agent = LlmAgent(
    name="weather_agent",
    model=config.DEFAULT_LLM_MODEL,
    description="Agent that answers questions about the current weather and forecasts.",
    instruction=WEATHER_AGENT_INSTRUCTION,
    tools=[weather_mcp_toolset],
)

# Exposed for `adk web app/agent_repo` and `adk eval`.
root_agent = weather_agent
