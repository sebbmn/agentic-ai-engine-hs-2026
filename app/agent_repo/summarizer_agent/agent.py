"""Summarizer agent – summarizes pasted texts, uploaded documents and web content,
then gets the summary reviewed by an external critic agent (A2A).

    summarizer_agent (SequentialAgent)
    ├─ summarizer        LlmAgent with file/web tools  → writes the summary
    └─ summary_critic    RemoteA2aAgent                → external agent reviews it
"""

import structlog
from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH, RemoteA2aAgent
from google.adk.tools import load_artifacts, url_context
from google.adk.tools.agent_tool import AgentTool
from google.adk.tools.google_search_tool import GoogleSearchTool
from google.adk.tools.load_web_page import load_web_page
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams

from app import config
from app.agent_repo.summarizer_agent.prompt import (
    SUMMARIZER_AGENT_INSTRUCTION,
    URL_CONTEXT_AGENT_INSTRUCTION,
)
from app.agent_repo.summarizer_agent.state import (
    LAST_SUMMARY_KEY,
    count_turn,
    get_summary_stats,
    save_summary_preferences,
)

logger = structlog.get_logger(__name__)


class _OptionalMcpToolset(McpToolset):
    """McpToolset that degrades gracefully if the MCP server is unreachable locally."""

    async def get_tools(self, readonly_context=None):
        try:
            return await super().get_tools(readonly_context)
        except Exception as exc:
            logger.warning(
                "Wikipedia MCP server unavailable – continuing without MCP tools",
                url=config.WIKIPEDIA_MCP_URL,
                error=str(exc),
            )
            return []


wikipedia_mcp_toolset = _OptionalMcpToolset(
    connection_params=StreamableHTTPConnectionParams(url=config.WIKIPEDIA_MCP_URL),
)


# Gemini built-in tools can't be combined with other tools in one agent.
# For google_search ADK does the wrapping itself (bypass_multi_tools_limit);
# for url_context we do it manually: a sub-agent whose only tool is url_context.
url_context_agent = LlmAgent(
    name="url_context_agent",
    model=config.DEFAULT_LLM_MODEL,
    description="Reads the content of web pages (given by URL) using Gemini's built-in URL context.",
    instruction=URL_CONTEXT_AGENT_INSTRUCTION,
    tools=[url_context],
)


summarizer = LlmAgent(
    name="summarizer",
    model=config.DEFAULT_LLM_MODEL,
    description="Agent that summarizes texts, uploaded documents and web content.",
    instruction=SUMMARIZER_AGENT_INSTRUCTION,
    tools=[
        # Uploaded files are stored as artifacts (SaveFilesAsArtifactsPlugin);
        # this tool lets the agent reload them in later turns.
        load_artifacts,
        # Gemini built-in tool. Built-in tools can't be combined with other tools,
        # so ADK wraps it in a search-only sub-agent (used as an agent tool).
        GoogleSearchTool(bypass_multi_tools_limit=True),
        # Gemini built-in url_context, wrapped manually in a sub-agent (see above).
        AgentTool(agent=url_context_agent),
        # Plain Python function tool: fetches the page on *our* server and returns
        # its text. ADK builds the tool schema from the signature and docstring.
        load_web_page,
        # External MCP server (Wikipedia API) for background context & article summaries.
        wikipedia_mcp_toolset,
        # State tools: write/read session state via ToolContext (see state.py).
        save_summary_preferences,
        get_summary_stats,
    ],
    # State: the final answer of each turn is saved as state["last_summary"].
    output_key=LAST_SUMMARY_KEY,
    # State: a callback that updates counters after every turn.
    after_agent_callback=count_turn,
)


# External agent, running as its own service and reached via A2A. ADK reads its
# agent card, then sends the conversation (request, source, tool results and the
# summary) as an A2A message. Session state is NOT shared across A2A.
summary_critic = RemoteA2aAgent(
    name="summary_critic",
    description="External agent that reviews the summary and returns scores and a verdict.",
    agent_card=f"{config.SUMMARY_CRITIC_URL.rstrip('/')}{AGENT_CARD_WELL_KNOWN_PATH}",
)


# Same ID as before, so the UI (upload button, artifacts panel) keeps working.
summarizer_agent = SequentialAgent(
    name="summarizer_agent",
    description="Summarizes texts, documents and web content; an external critic reviews each summary.",
    sub_agents=[summarizer, summary_critic],
)

# Exposed for `adk web app/agent_repo` and `adk eval`.
root_agent = summarizer_agent


# Display names and icons for the chat UI (one bubble per team member).
MEMBERS: dict[str, dict] = {
    "summarizer": {"label": "Summarizer", "icon": "📝"},
    "summary_critic": {"label": "Critic (A2A)", "icon": "🧐"},
}
