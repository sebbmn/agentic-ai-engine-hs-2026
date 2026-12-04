"""Agent registry – maps agent_id to LlmAgent instances and display metadata.

To add a new agent:
  1. Create a new sub-package under agent_repo/
  2. Import the agent here
  3. Add an entry to AGENT_REGISTRY
"""

from google.adk.agents import LlmAgent

from app.agent_repo.greeting_agent import greeting_agent
from app.agent_repo.summarizer_agent import summarizer_agent
from app.agent_repo.weather_agent import weather_agent


AGENT_REGISTRY: dict[str, dict] = {
    "greeting_agent": {
        "agent": greeting_agent,
        "label": "Welcome",
        "description": "Welcomes students and helps them get started.",
        "icon": "👋",
    },
    "summarizer_agent": {
        "agent": summarizer_agent,
        "label": "Summarizer",
        "description": "Summarizes texts and uploaded documents.",
        "icon": "📝",
        "has_artifacts": True,
    },
    "weather_agent": {
        "agent": weather_agent,
        "label": "Weather",
        "description": "Answers weather questions via the weather MCP server.",
        "icon": "🌤️",
    },
}


def get_agent(agent_id: str) -> LlmAgent:
    """Look up an agent by ID. Raises KeyError if not found."""
    entry = AGENT_REGISTRY[agent_id]
    return entry["agent"]


def list_agents() -> list[dict]:
    """Return metadata for all registered agents (for the UI).

    The UI also understands the optional flags ``has_artifacts``,
    ``has_memory`` and ``has_rag``; when set to True it shows the
    corresponding panel for that agent.
    """
    return [
        {
            "id": agent_id,
            "label": meta["label"],
            "description": meta["description"],
            "icon": meta["icon"],
            "has_artifacts": meta.get("has_artifacts", False),
            "has_memory": meta.get("has_memory", False),
            "has_rag": meta.get("has_rag", False),
        }
        for agent_id, meta in AGENT_REGISTRY.items()
    ]
