"""Agent repository – central registry of all available agents."""

from .agent_registry import AGENT_REGISTRY, get_agent, list_agents
from .greeting_agent import greeting_agent
from .summarizer_agent import summarizer_agent
from .weather_agent import weather_agent
from .pitch_panel_agent import pitch_panel_agent

__all__ = [
	"greeting_agent",
	"summarizer_agent",
	"weather_agent",
	"pitch_panel_agent",
	"AGENT_REGISTRY",
	"get_agent",
	"list_agents",
]
