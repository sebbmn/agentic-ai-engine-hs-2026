"""Summarizer agent – summarizes pasted texts and uploaded documents."""

from google.adk.agents import LlmAgent
from google.adk.tools import load_artifacts
from google.adk.tools.google_search_tool import GoogleSearchTool

from app import config
from app.agent_repo.summarizer_agent.prompt import SUMMARIZER_AGENT_INSTRUCTION


summarizer_agent = LlmAgent(
    name="summarizer_agent",
    model=config.DEFAULT_LLM_MODEL,
    description="Agent that summarizes texts and uploaded documents.",
    instruction=SUMMARIZER_AGENT_INSTRUCTION,
    tools=[
        # Uploaded files are stored as artifacts (SaveFilesAsArtifactsPlugin);
        # this tool lets the agent reload them in later turns.
        load_artifacts,
        # Gemini built-in tool. Built-in tools can't be combined with other tools,
        # so ADK wraps it in a search-only sub-agent (used as an agent tool).
        GoogleSearchTool(bypass_multi_tools_limit=True),
    ],
)
