"""Summarizer agent – summarizes pasted texts, uploaded documents and web content."""

from google.adk.agents import LlmAgent
from google.adk.tools import load_artifacts, url_context
from google.adk.tools.agent_tool import AgentTool
from google.adk.tools.google_search_tool import GoogleSearchTool
from google.adk.tools.load_web_page import load_web_page

from app import config
from app.agent_repo.summarizer_agent.prompt import (
    SUMMARIZER_AGENT_INSTRUCTION,
    URL_CONTEXT_AGENT_INSTRUCTION,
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


summarizer_agent = LlmAgent(
    name="summarizer_agent",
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
    ],
)
