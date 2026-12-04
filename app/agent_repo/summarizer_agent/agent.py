"""Summarizer agent – summarizes pasted texts and uploaded documents."""

from google.adk.agents import LlmAgent
from google.adk.tools import load_artifacts

from app import config
from app.agent_repo.summarizer_agent.prompt import SUMMARIZER_AGENT_INSTRUCTION


summarizer_agent = LlmAgent(
    name="summarizer_agent",
    model=config.DEFAULT_LLM_MODEL,
    description="Agent that summarizes texts and uploaded documents.",
    instruction=SUMMARIZER_AGENT_INSTRUCTION,
    # Uploaded files are stored as artifacts (SaveFilesAsArtifactsPlugin);
    # this tool lets the agent reload them in later turns.
    tools=[load_artifacts],
)
