"""Agent registry – maps agent_id to agent instances (LlmAgent or agent teams) and display metadata.

To add a new agent:
  1. Create a new sub-package under agent_repo/
  2. Import the agent here
  3. Add an entry to AGENT_REGISTRY
"""

from google.adk.agents import BaseAgent

from app.agent_repo.greeting_agent import greeting_agent
from app.agent_repo.memory_agent import memory_agent
from app.agent_repo.summarizer_agent import MEMBERS as SUMMARIZER_MEMBERS, summarizer_agent
from app.agent_repo.weather_agent import weather_agent
from app.agent_repo.pitch_panel_agent import MEMBERS as PITCH_PANEL_MEMBERS, pitch_panel_agent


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
        "description": "Summarizes texts, documents and web pages; an external critic reviews each summary.",
        "icon": "📝",
        "has_artifacts": True,
        "members": SUMMARIZER_MEMBERS,
        # Static intro: otherwise "Hello" would be summarized and then critiqued.
        "intro": (
            "📝 Hi! Paste a text, upload a file, share a URL or name a topic and I'll summarize it. "
            "An external **critic agent** (connected via A2A) then reviews every summary."
        ),
    },
    "weather_agent": {
        "agent": weather_agent,
        "label": "Weather",
        "description": "Answers weather questions via the weather MCP server.",
        "icon": "🌤️",
    },
    "memory_agent": {
        "agent": memory_agent,
        "label": "Memory",
        "description": "Personal assistant that remembers you across sessions (Memory Bank).",
        "icon": "🧠",
        # Shows the Memory panel with the facts stored for this agent.
        "has_memory": True,
    },
    "pitch_panel_agent": {
        "agent": pitch_panel_agent,
        "label": "Pitch Panel",
        "description": "Pitch your startup idea to a panel of AI investors.",
        "icon": "🦈",
        # Upload button (pitch deck) + Artifacts panel (generated PDF/Markdown report).
        "has_artifacts": True,
        # Display names/icons of the team members (one chat bubble each).
        "members": PITCH_PANEL_MEMBERS,
        # Shown by the UI instead of asking the agent to introduce itself
        # (a team would treat "Hello" as a pitch and run the whole workflow).
        "intro": (
            "🦈 Welcome to the **Pitch Panel**! Pitch your startup idea in a few sentences "
            "or upload your pitch deck. Our market analyst checks it against reality, Victoria, "
            "Sam and Felix judge it and debate it out, the host announces the verdict, and the "
            "clerk saves the report as **PDF and Markdown** in the Artifacts panel."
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
    ``members`` maps sub-agent names of a team to display labels/icons.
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
            "members": meta.get("members", {}),
        }
        for agent_id, meta in AGENT_REGISTRY.items()
    ]
