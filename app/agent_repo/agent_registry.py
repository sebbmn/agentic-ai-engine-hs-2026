"""Agent registry – maps agent_id to agent instances (LlmAgent or agent teams) and display metadata.

To add a new agent:
  1. Create a new sub-package under agent_repo/
  2. Import the agent here
  3. Add an entry to AGENT_REGISTRY
"""

from google.adk.agents import BaseAgent

from app.agent_repo.greeting_agent import greeting_agent
from app.agent_repo.summarizer_agent import summarizer_agent
from app.agent_repo.weather_agent import weather_agent
from app.agent_repo.pitch_panel_agent import pitch_panel_agent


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
    "pitch_panel_agent": {
        "agent": pitch_panel_agent,
        "label": "Pitch Panel",
        "description": "Pitch your startup idea to a panel of AI investors.",
        "icon": "🦈",
        # Shown by the UI instead of asking the agent to introduce itself
        # (a team would treat "Hello" as a pitch and run the whole workflow).
        "intro": (
            "🦈 Welcome to the **Pitch Panel**! Pitch your startup idea in a few sentences. "
            "Our market analyst checks it against reality, three investors judge it, "
            "and the host announces the verdict."
        ),
    },
}


def get_agent(agent_id: str) -> BaseAgent:
    """Look up an agent by ID. Raises KeyError if not found."""
    entry = AGENT_REGISTRY[agent_id]
    return entry["agent"]


def list_agents() -> list[dict]:
    """Return metadata for all registered agents (for the UI).

    The UI also understands the optional flags ``has_artifacts``,
    ``has_memory`` and ``has_rag``; when set to True it shows the
    corresponding panel for that agent. If ``intro`` is set, the UI shows
    it as a static welcome message instead of prompting the agent.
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
            "intro": meta.get("intro"),
        }
        for agent_id, meta in AGENT_REGISTRY.items()
    ]
